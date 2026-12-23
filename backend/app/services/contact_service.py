import uuid
from datetime import datetime, timedelta
from typing import Iterable, Optional

from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contact import Contact
from app.models.deal import Deal
from app.models.message import Message
from app.models.user import User
from app.services import (
    access_service,
    claim_service,
    owner_service,
    routing_service,
    workbench_link_service,
)
from app.utils.phone import normalize_phone, phone_for_storage

VALID_STATUSES = {"lead", "following", "negotiating", "won", "lost"}
VALID_PRIORITIES = {"high", "mid", "low"}


async def list_contacts(
    db: AsyncSession,
    current_user: User,
    search: Optional[str] = None,
    industry: Optional[str] = None,
    assigned_to: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "created_at",
    order: str = "desc",
    is_archived: int = 0,
    unassigned: int = 0,
) -> dict:
    query = select(Contact).where(
        Contact.deleted_at.is_(None),
        Contact.is_archived == is_archived,
    )

    # Data permission
    if current_user.role == "sales":
        query = query.where(Contact.assigned_to == current_user.id)
    elif current_user.role == "manager":
        team_ids_q = select(User.id).where(User.manager_id == current_user.id)
        team_result = await db.execute(team_ids_q)
        team_ids = [r for r in team_result.scalars().all()]
        team_ids.append(current_user.id)
        query = query.where(Contact.assigned_to.in_(team_ids))

    # Filters
    if search:
        query = query.where(
            or_(
                Contact.name.ilike(f"%{search}%"),
                Contact.company.ilike(f"%{search}%"),
            )
        )
    if industry:
        query = query.where(Contact.industry == industry)
    if assigned_to:
        query = query.where(Contact.assigned_to == assigned_to)
    # Stacks on the data permission above: sales and managers only ever reach
    # owned customers, so for them this narrows to nothing rather than widening.
    if unassigned:
        query = query.where(Contact.assigned_to.is_(None))

    # Count
    count_q = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_q)).scalar() or 0

    # Sort
    deal_amount_subq = (
        select(func.coalesce(func.sum(Deal.amount), 0))
        .where(Deal.contact_id == Contact.id, Deal.deleted_at.is_(None))
        .correlate(Contact)
        .scalar_subquery()
    )
    if sort_by == "deal_value":
        sort_expr = deal_amount_subq.desc() if order == "desc" else deal_amount_subq.asc()
        query = query.order_by(sort_expr)
    else:
        sort_col = getattr(Contact, sort_by, Contact.created_at)
        query = query.order_by(sort_col.desc() if order == "desc" else sort_col.asc())

    # Paginate
    page_size = min(page_size, 100)
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    contacts = result.scalars().all()

    # Bulk fetch deal summaries
    contact_ids = [c.id for c in contacts]
    deal_summary = await _bulk_deal_summary(db, contact_ids)
    conflicts = await _phone_conflicts_for(db, current_user, contacts)
    reply_windows = await _reply_windows_for(db, contact_ids)
    claims = await claims_for(db, contacts)

    # Enrich with assigned_to_name
    data = []
    user_cache: dict[str, str] = {}
    for c in contacts:
        d = _contact_to_dict(c)
        d["phone_conflict"] = c.phone in conflicts
        d["wa_reply_window_until"] = reply_windows.get(c.id)
        d.update(claims[c.id])
        if c.assigned_to:
            if c.assigned_to not in user_cache:
                u = await db.execute(select(User.name).where(User.id == c.assigned_to))
                user_cache[c.assigned_to] = u.scalar() or ""
            d["assigned_to_name"] = user_cache[c.assigned_to]
        d["total_deal_amount"] = deal_summary.get(c.id, {}).get("total", 0.0)
        d["deal_count"] = deal_summary.get(c.id, {}).get("count", 0)
        d["sources"] = deal_summary.get(c.id, {}).get("sources", [])
        data.append(d)

    return {"data": data, "total": total, "page": page, "page_size": page_size}


async def get_contact(
    db: AsyncSession, contact_id: str, current_user: Optional[User] = None
) -> Optional[dict]:
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.deleted_at.is_(None))
    )
    contact = result.scalar_one_or_none()
    if not contact:
        return None

    d = _contact_to_dict(contact)
    conflicts = await _phone_conflicts_for(db, current_user, [contact])
    d["phone_conflict"] = contact.phone in conflicts
    if contact.assigned_to:
        u = await db.execute(select(User.name).where(User.id == contact.assigned_to))
        d["assigned_to_name"] = u.scalar() or ""
    summary = await _bulk_deal_summary(db, [contact_id])
    d["total_deal_amount"] = summary.get(contact_id, {}).get("total", 0.0)
    d["deal_count"] = summary.get(contact_id, {}).get("count", 0)
    d["sources"] = summary.get(contact_id, {}).get("sources", [])
    d["wa_reply_window_until"] = (await _reply_windows_for(db, [contact_id])).get(contact_id)
    d.update((await claims_for(db, [contact]))[contact.id])
    # Detail only, not the list (docs/chatbot-workbench.md 5.2).
    d["workbench_reply_available"] = (
        workbench_link_service.is_configured() and await _has_whatsapp_message(db, contact_id)
    )
    return d


async def _has_whatsapp_message(db: AsyncSession, contact_id: str) -> bool:
    return bool(
        await db.scalar(
            select(exists().where(Message.contact_id == contact_id, Message.channel == "whatsapp"))
        )
    )


async def create_contact(db: AsyncSession, data: dict, current_user: User) -> dict:
    if data.get("assigned_to"):
        await _validate_assigned_user(db, data["assigned_to"])
    elif current_user.role == "sales":
        data["assigned_to"] = current_user.id

    contact = Contact(
        id=str(uuid.uuid4()),
        name=data["name"],
        company=data.get("company"),
        industry=data.get("industry"),
        email=data.get("email"),
        phone=phone_for_storage(data.get("phone")),
        address=data.get("address"),
        notes=data.get("notes"),
        tags=data.get("tags"),
        autocount_customer_code=data.get("autocount_customer_code"),
    )
    await owner_service.set_owner(db, contact, data.get("assigned_to"), notify=False)
    db.add(contact)
    await db.flush()

    # Auto-assign via routing if no explicit assignee
    if not contact.assigned_to:
        assigned = await routing_service.assign_contact(db, contact)
        if assigned:
            await owner_service.set_owner(db, contact, assigned, notify=False)

    # Auto-create initial Deal
    from app.models.deal import Deal as DealModel

    deal = DealModel(
        id=str(uuid.uuid4()),
        contact_id=contact.id,
        title=data.get("initial_title"),
        status=data.get("initial_status", "lead"),
        priority=data.get("initial_priority", "mid"),
        amount=data.get("initial_amount", 0.0),
        source=data.get("initial_source"),
        assigned_to=contact.assigned_to,
        won_at=datetime.utcnow() if data.get("initial_status") == "won" else None,
        # Created as lost: the time is kept, the reason left empty
        # (docs/deal-lost-reason.md 4.2).
        lost_at=datetime.utcnow() if data.get("initial_status") == "lost" else None,
    )
    db.add(deal)
    await db.flush()

    return _contact_to_dict(contact)


async def update_contact(
    db: AsyncSession, contact_id: str, data: dict, current_user: User
) -> Optional[dict]:
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.deleted_at.is_(None))
    )
    contact = result.scalar_one_or_none()
    if not contact:
        return None

    if "assigned_to" in data and not data["assigned_to"]:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="assigned_to cannot be empty when updating")
    if "assigned_to" in data and data["assigned_to"]:
        await _validate_assigned_user(db, data["assigned_to"])

    new_assignee = data.get("assigned_to")
    reassigned = bool(new_assignee) and new_assignee != contact.assigned_to
    old_phone = normalize_phone(contact.phone)

    allowed_fields = {
        "name",
        "company",
        "industry",
        "email",
        "phone",
        "address",
        "notes",
        "tags",
        "last_contact",
        "is_archived",
        "autocount_customer_code",
    }
    for key, value in data.items():
        if key in allowed_fields and value is not None and hasattr(contact, key):
            if key == "phone":
                value = phone_for_storage(value)
            setattr(contact, key, value)
    contact.updated_at = datetime.utcnow()

    if reassigned:
        # After the other fields, so a number changed in the same edit is the
        # one whose landing is notified (docs/chatbot-workbench.md 4.2, 4.3).
        await owner_service.set_owner(db, contact, new_assignee, notify=True)
        # A claim says who is replying for the previous owner; it means nothing
        # after the handover (docs/chatbot-phase3.md 5.2).
        contact.reply_claimed_by = None
        contact.reply_claimed_until = None
        # Message.assigned_to is a copy of the owner taken when the message was
        # stored, and the inbox filters on it. Without this the new owner would
        # inherit the customer but see none of the conversation, while the
        # previous owner would still see all of it.
        await db.execute(
            update(Message).where(Message.contact_id == contact.id).values(assigned_to=new_assignee)
        )

    # After the change of owner: the old and the new number may now land
    # elsewhere (docs/chatbot-workbench.md 4.3 rule 2). The BSUID cannot be
    # edited here.
    new_phone = normalize_phone(contact.phone)
    if new_phone != old_phone:
        await owner_service.reland(db, contact, [(old_phone, None), (new_phone, None)])

    await db.flush()
    return _contact_to_dict(contact)


async def archive_contact(db: AsyncSession, contact_id: str, is_archived: int) -> Optional[dict]:
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.deleted_at.is_(None))
    )
    contact = result.scalar_one_or_none()
    if not contact:
        return None
    contact.is_archived = is_archived
    contact.updated_at = datetime.utcnow()
    await db.flush()
    return _contact_to_dict(contact)


async def soft_delete_contact(db: AsyncSession, contact_id: str) -> bool:
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.deleted_at.is_(None))
    )
    contact = result.scalar_one_or_none()
    if not contact:
        return False
    now = datetime.utcnow()
    contact.deleted_at = now
    # Its number and BSUID now land elsewhere or nowhere; its own owner stays
    # and is not notified (docs/chatbot-workbench.md 4.3 rule 2, example 11).
    await owner_service.reland(
        db,
        contact,
        [(normalize_phone(contact.phone), None), (None, contact.whatsapp_bsuid or None)],
    )

    # Cascade soft-delete all deals for this contact
    from app.services.deal_service import cascade_delete_by_contact

    await cascade_delete_by_contact(db, contact_id)

    await db.flush()
    return True


async def find_phone_conflicts(db: AsyncSession, phones: Iterable[Optional[str]]) -> set[str]:
    """The given numbers that two or more non-deleted contacts share.

    Numbers are normalized first and compared with the stored value as is
    (stored numbers are normalized by CRM-TASK-009). Ones that cannot be
    normalized -- blank and None included -- never count as a conflict. Nothing
    is stored: renaming or deleting the duplicate makes the conflict go away.
    """
    normalized = {n for n in (normalize_phone(p) for p in phones) if n is not None}
    if not normalized:
        return set()
    result = await db.execute(
        select(Contact.phone)
        .where(Contact.phone.in_(normalized), Contact.deleted_at.is_(None))
        .group_by(Contact.phone)
        .having(func.count(Contact.id) > 1)
    )
    return set(result.scalars().all())


async def _phone_conflicts_for(
    db: AsyncSession, current_user: Optional[User], contacts: Iterable[Contact]
) -> set[str]:
    """Stored numbers among `contacts` that are in conflict, in one query.
    Only admins resolve conflicts, so for everyone else nothing is looked up
    and the set is empty."""
    if current_user is None or current_user.role != "admin":
        return set()
    return await find_phone_conflicts(db, [c.phone for c in contacts])


async def import_contacts(
    db: AsyncSession,
    rows: list[dict],
    current_user: User,
    auto_assign: bool = False,
    assign_strategy: str = "rules",
    skip_duplicates: bool = True,
) -> dict:
    """Import contacts from parsed Excel rows.

    Row with customer_id: only add a new Deal to the existing Contact.
    Row without customer_id: create new Contact + initial Deal, unless
    `skip_duplicates` and its phone or email is already taken
    (docs/contact-duplicate-hints.md 5.3, 6.3, 9.3 and 9.9).
    """
    from app.models.deal import Deal as DealModel
    from app.models.user import User as UserModel

    inserted = 0
    deals_added = 0
    skipped = 0
    errors = []

    # Cache active users by email
    active_users: dict[str, str] = {}
    user_result = await db.execute(
        select(UserModel.id, UserModel.email).where(UserModel.is_active == True)
    )
    for uid, uemail in user_result.all():
        active_users[uemail] = uid

    # Normalized phone and email of the contacts this import inserted -> sheet row.
    imported_phones: dict[str, int] = {}
    imported_emails: dict[str, int] = {}

    for i, row in enumerate(rows, start=2):
        row_errors = []

        assigned_email = (row.get("assigned_to_email") or "").strip()
        assigned_user_id = None
        if assigned_email:
            assigned_user_id = active_users.get(assigned_email)
            # Someone the importer may not assign to reads the same as a missing
            # account, so the sheet cannot probe which emails exist.
            if assigned_user_id and not await access_service.may_assign_to(
                db, current_user, assigned_user_id
            ):
                assigned_user_id = None
            if not assigned_user_id:
                row_errors.append(
                    {
                        "row": i,
                        "field": "assigned_to_email",
                        "message": "Sales account not found or inactive",
                    }
                )

        status = (row.get("status") or "").strip() or "lead"
        if status not in VALID_STATUSES:
            row_errors.append({"row": i, "field": "status", "message": f"Invalid status: {status}"})
            status = "lead"

        priority = (row.get("priority") or "").strip() or "mid"
        if priority not in VALID_PRIORITIES:
            priority = "mid"

        customer_id = (row.get("id") or "").strip()

        if customer_id:
            # Mode: add Deal to existing Contact
            existing = await db.execute(
                select(Contact).where(Contact.id == customer_id, Contact.deleted_at.is_(None))
            )
            contact = existing.scalar_one_or_none()
            # Someone else's customer reads the same as a missing one.
            if not contact or not await access_service.may_access_contact(
                db, current_user, customer_id
            ):
                errors.append(
                    {
                        "row": i,
                        "field": "customer_id",
                        "message": f"Contact not found: {customer_id}",
                    }
                )
                skipped += 1
                continue

            if row_errors:
                errors.extend(row_errors)
                skipped += 1
                continue

            try:
                amount = float(row.get("deal_value") or 0)
            except (ValueError, TypeError):
                amount = 0.0

            deal = DealModel(
                id=str(uuid.uuid4()),
                contact_id=customer_id,
                title=(row.get("deal_title") or "").strip() or None,
                status=status,
                priority=priority,
                amount=amount,
                assigned_to=assigned_user_id or contact.assigned_to,
                won_at=datetime.utcnow() if status == "won" else None,
                lost_at=datetime.utcnow() if status == "lost" else None,
            )
            db.add(deal)
            deals_added += 1

        else:
            # Mode: create new Contact + initial Deal
            name = (row.get("name") or "").strip()
            if not name:
                row_errors.append({"row": i, "field": "name", "message": "Name is required"})

            email = (row.get("email") or "").strip()
            if email and "@" not in email:
                row_errors.append({"row": i, "field": "email", "message": "Invalid email format"})

            if row_errors:
                errors.extend(row_errors)
                skipped += 1
                continue

            normalized_phone = normalize_phone(row.get("phone") or None)
            normalized_email = email.lower() or None
            if skip_duplicates:
                duplicate = await _import_duplicate(
                    db, normalized_phone, normalized_email, imported_phones, imported_emails
                )
                if duplicate is not None:
                    field, reason = duplicate
                    errors.append(
                        {"row": i, "field": field, "message": f"Possible duplicate: {reason}"}
                    )
                    skipped += 1
                    continue

            try:
                amount = float(row.get("deal_value") or 0)
            except (ValueError, TypeError):
                amount = 0.0

            tags_str = (row.get("tags") or "").strip()
            tags = [t.strip() for t in tags_str.split(",") if t.strip()] if tags_str else None

            final_assigned = assigned_user_id or (
                current_user.id if current_user.role == "sales" else None
            )

            contact = Contact(
                id=str(uuid.uuid4()),
                name=name,
                company=row.get("company") or None,
                industry=row.get("industry") or None,
                email=email or None,
                phone=phone_for_storage(row.get("phone") or None),
                address=row.get("address") or None,
                notes=row.get("notes") or None,
                tags=tags,
            )
            # Rows carrying no owner of their own: without this, an import run by
            # an admin leaves every contact ownerless, and an ownerless contact is
            # invisible to sales and managers in both the list and the inbox.
            # Resolved before the flush so the deal below inherits the same owner.
            if auto_assign and not final_assigned:
                if assign_strategy == "me":
                    final_assigned = current_user.id
                else:
                    final_assigned = await routing_service.assign_by_strategy(
                        db, contact, assign_strategy
                    )
            await owner_service.set_owner(db, contact, final_assigned, notify=False)

            db.add(contact)
            await db.flush()

            deal = DealModel(
                id=str(uuid.uuid4()),
                contact_id=contact.id,
                title=(row.get("deal_title") or "").strip() or None,
                status=status,
                priority=priority,
                amount=amount,
                assigned_to=final_assigned,
                won_at=datetime.utcnow() if status == "won" else None,
                lost_at=datetime.utcnow() if status == "lost" else None,
            )
            db.add(deal)
            inserted += 1
            if normalized_phone is not None:
                imported_phones.setdefault(normalized_phone, i)
            if normalized_email is not None:
                imported_emails.setdefault(normalized_email, i)

    await db.flush()
    return {
        "total": len(rows),
        "inserted": inserted,
        "deals_added": deals_added,
        "skipped": skipped,
        "errors": errors,
    }


async def _import_duplicate(
    db: AsyncSession,
    phone: Optional[str],
    email: Optional[str],
    imported_phones: dict[str, int],
    imported_emails: dict[str, int],
) -> Optional[tuple[str, str]]:
    """The field and reason of the first rule a new import row hits, in the
    order of docs/contact-duplicate-hints.md 9.9, or None. Rules and
    normalization are duplicate_service's `phone` and `email`; the other
    customer is never named.

    The rows this import inserted are already flushed, so the database checks
    see them too, but any of them sharing the value is caught by the sheet
    check that comes first.
    """
    if phone is not None:
        if phone in imported_phones:
            return "phone", f"same phone as row {imported_phones[phone]}"
        # Stored numbers are already normalized (CRM-TASK-009).
        taken = await db.execute(
            select(Contact.id).where(Contact.deleted_at.is_(None), Contact.phone == phone).limit(1)
        )
        if taken.first() is not None:
            return "phone", "same phone as an existing contact"
    if email is not None:
        if email in imported_emails:
            return "email", f"same email as row {imported_emails[email]}"
        taken = await db.execute(
            select(Contact.id)
            .where(Contact.deleted_at.is_(None), func.lower(func.trim(Contact.email)) == email)
            .limit(1)
        )
        if taken.first() is not None:
            return "email", "same email as an existing contact"
    return None


async def _validate_assigned_user(db: AsyncSession, user_id: str) -> None:
    result = await db.execute(select(User).where(User.id == user_id, User.is_active == True))
    user = result.scalar_one_or_none()
    if not user:
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail="Assigned sales user not found or inactive")


async def _bulk_deal_summary(db: AsyncSession, contact_ids: list[str]) -> dict:
    if not contact_ids:
        return {}
    r = await db.execute(
        select(
            Deal.contact_id,
            func.count(Deal.id).label("cnt"),
            func.coalesce(func.sum(Deal.amount), 0).label("total"),
        )
        .where(Deal.contact_id.in_(contact_ids), Deal.deleted_at.is_(None))
        .group_by(Deal.contact_id)
    )
    summary = {
        row.contact_id: {"count": row.cnt, "total": float(row.total), "sources": []}
        for row in r.all()
    }
    r = await db.execute(
        select(Deal.contact_id, Deal.source)
        .where(
            Deal.contact_id.in_(contact_ids),
            Deal.deleted_at.is_(None),
            Deal.source.is_not(None),
        )
        .distinct()
        .order_by(Deal.contact_id, Deal.source)
    )
    for row in r.all():
        summary[row.contact_id]["sources"].append(row.source)
    return summary


def _handover_in_effect(contact: Contact) -> bool:
    """Marked as taken over but past (or without) its expiry reads as the AI
    answering again; the chatbot does not push an event when it expires."""
    expires_at = contact.wa_handover_expires_at
    if not contact.wa_handover_active or expires_at is None:
        return False
    return expires_at > datetime.utcnow()


def _isoformat(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _contact_to_dict(contact: Contact) -> dict:
    return {
        "id": contact.id,
        "name": contact.name,
        "company": contact.company,
        "industry": contact.industry,
        "email": contact.email,
        "phone": contact.phone,
        "address": contact.address,
        "notes": contact.notes,
        "assigned_to": contact.assigned_to,
        "assigned_to_name": None,
        "last_contact": contact.last_contact.isoformat() if contact.last_contact else None,
        "tags": contact.tags,
        "is_archived": contact.is_archived,
        "autocount_customer_code": contact.autocount_customer_code,
        "total_deal_amount": 0.0,
        "deal_count": 0,
        "sources": [],
        "wa_handover_active": _handover_in_effect(contact),
        # Naive UTC like created_at; ok() marks them with Z on the way out.
        "wa_handover_expires_at": _isoformat(contact.wa_handover_expires_at),
        "wa_handover_updated_at": _isoformat(contact.wa_handover_updated_at),
        "wa_reply_window_until": None,
        "created_at": contact.created_at.isoformat() if contact.created_at else None,
        "updated_at": contact.updated_at.isoformat() if contact.updated_at else None,
    }


async def _reply_windows_for(db: AsyncSession, contact_ids: list[str]) -> dict[str, datetime]:
    if not contact_ids:
        return {}
    result = await db.execute(
        select(Message.contact_id, func.max(Message.created_at))
        .where(
            Message.contact_id.in_(contact_ids),
            Message.channel == "whatsapp",
            Message.direction == "inbound",
        )
        .group_by(Message.contact_id)
    )
    return {contact_id: created_at + timedelta(hours=24) for contact_id, created_at in result.all()}


CLAIMED_MESSAGE = "Another user is replying to this customer."


async def _user_names(db: AsyncSession, user_ids: Iterable[Optional[str]]) -> dict[str, str]:
    ids = {user_id for user_id in user_ids if user_id}
    if not ids:
        return {}
    return dict((await db.execute(select(User.id, User.name).where(User.id.in_(ids)))).all())


def empty_claim() -> dict:
    return {"reply_claimed_by": None, "reply_claimed_by_name": None, "reply_claimed_until": None}


def _claim_fields(held: Optional[tuple[str, datetime]], names: dict[str, str]) -> dict:
    if held is None:
        return empty_claim()
    # Naive UTC datetimes, marked with Z by ok() like wa_reply_window_until.
    return {
        "reply_claimed_by": held[0],
        "reply_claimed_by_name": names.get(held[0]),
        "reply_claimed_until": held[1],
    }


async def claims_for(db: AsyncSession, contacts: Iterable) -> dict[str, dict]:
    """The valid claim of each contact as the three reply_claimed_* fields, with
    every claimant's name in one query; an expired claim reads as none
    (docs/chatbot-phase3.md 5.2). Anything with the contact's id and two claim
    columns will do."""
    now = datetime.utcnow()
    held = {contact.id: claim_service.active_claim(contact, now) for contact in contacts}
    names = await _user_names(db, (claim[0] for claim in held.values() if claim))
    return {contact_id: _claim_fields(claim, names) for contact_id, claim in held.items()}


async def claims_for_contact_ids(db: AsyncSession, contact_ids: Iterable[str]) -> dict[str, dict]:
    """claims_for with the contacts read in one query; unknown ids are left out."""
    ids = set(contact_ids)
    if not ids:
        return {}
    rows = await db.execute(
        select(Contact.id, Contact.reply_claimed_by, Contact.reply_claimed_until).where(
            Contact.id.in_(ids)
        )
    )
    return await claims_for(db, rows.all())


async def claim_to_dict(db: AsyncSession, result: claim_service.ClaimResult) -> dict:
    """A successful claim and, after a takeover, whose claim it replaced."""
    names = await _user_names(db, (result.claimed_by, result.taken_over_from))
    return {
        "reply_claimed_by": result.claimed_by,
        "reply_claimed_by_name": names.get(result.claimed_by),
        "reply_claimed_until": result.claimed_until,
        "taken_over_from": result.taken_over_from,
        "taken_over_from_name": names.get(result.taken_over_from),
    }


async def claim_conflict_fields(
    db: AsyncSession, claimed_by: Optional[str], claimed_until: Optional[datetime]
) -> dict:
    """`fields` of a 409 CLAIMED; the name is empty once the user is gone."""
    names = await _user_names(db, (claimed_by,))
    return {
        "claimed_by": claimed_by,
        "claimed_by_name": names.get(claimed_by),
        "claimed_until": claimed_until,
    }


def handover_to_dict(contact: Contact) -> dict:
    return {
        "wa_handover_active": _handover_in_effect(contact),
        "wa_handover_expires_at": _isoformat(contact.wa_handover_expires_at),
        "wa_handover_updated_at": _isoformat(contact.wa_handover_updated_at),
    }
