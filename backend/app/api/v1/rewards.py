from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.api.v1.router import _client_ip
from app.core.database import get_db
from app.core.rate_limit import WindowLimiter
from app.models.reward_entities import RewardSettings
from app.services.rewards import admin, engine, store, views
from app.services.rewards.common import STAFF_ROLES, RewardError, read_settings

router = APIRouter()
_limiter = WindowLimiter()

# Largest whole number the web page can hold exactly.
_MAX = 9_000_000_000_000


class Strict(BaseModel):
    """Unknown fields are refused, so a request cannot quietly try to set a balance or level."""

    model_config = ConfigDict(extra="forbid")


class RedeemIn(Strict):
    item_id: UUID
    request_key: str = Field(min_length=8, max_length=80)


class AnswersIn(Strict):
    answers: list[int] = Field(max_length=50)


class SettingsIn(Strict):
    enabled: bool | None = None
    include_history: bool | None = None
    monthly_budget_cents: int | None = Field(default=None, ge=0, le=_MAX)
    point_cost_micros: int | None = Field(default=None, ge=0, le=1_000_000_000)
    backup_ref: str | None = Field(default=None, max_length=200)
    shared_secret_confirmed: bool | None = None


class RuleIn(Strict):
    id: UUID | None = None
    code: str = Field(pattern=r"^[a-z0-9_]{3,48}$")
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)
    metric: str
    threshold: int = Field(ge=1, le=1000)
    points: int = Field(ge=0, le=1_000_000)
    active: bool = True


class TierIn(Strict):
    id: UUID
    name: str = Field(min_length=2, max_length=80)
    min_tenure_days: int = Field(ge=0, le=10_000)
    min_lifetime_points: int = Field(ge=0, le=_MAX)
    min_activities: int = Field(ge=0, le=10_000)
    benefits: list[str] = Field(max_length=20)


class MilestoneIn(Strict):
    id: UUID | None = None
    days: int = Field(ge=1, le=10_000)
    name: str = Field(min_length=2, max_length=120)
    points: int = Field(ge=0, le=1_000_000)
    benefit: str = Field(default="", max_length=240)
    active: bool = True


class MissionIn(Strict):
    id: UUID | None = None
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)
    metric: str
    target: int = Field(ge=1, le=1000)
    period: str = "once"
    points: int = Field(ge=1, le=1_000_000)
    status: str = "paused"
    min_tier: str = "BRONZE"
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    campaign_id: UUID | None = None


class CatalogIn(Strict):
    id: UUID | None = None
    code: str = Field(pattern=r"^[a-z0-9-]{3,48}$")
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)
    icon: str = Field(default="", max_length=300)
    conditions: str = Field(default="", max_length=500)
    points: int = Field(ge=1, le=_MAX)
    cost_cents: int = Field(ge=0, le=_MAX)
    stock: int | None = Field(default=None, ge=0, le=1_000_000)
    per_user_limit: int = Field(default=1, ge=0, le=1000)
    min_tier: str = "BRONZE"
    voucher_days: int = Field(default=90, ge=0, le=3650)
    active: bool = False
    starts_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None
    campaign_id: UUID | None = None


class CampaignIn(Strict):
    id: UUID | None = None
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)
    status: str = "paused"
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    budget_points: int = Field(default=0, ge=0, le=_MAX)
    budget_cents: int = Field(default=0, ge=0, le=_MAX)


class AllocationIn(Strict):
    amount_cents: int = Field(ge=-_MAX, le=_MAX)
    source_kind: str
    source_ref: str = Field(max_length=200)
    note: str = Field(default="", max_length=500)


class AdjustmentIn(Strict):
    user_id: UUID
    points: int
    reason: str = Field(max_length=500)
    request_key: str = Field(min_length=8, max_length=80)


class ReasonIn(Strict):
    reason: str = Field(max_length=500)


class SuspensionIn(ReasonIn):
    suspended: bool


class SettleIn(Strict):
    note: str = Field(default="", max_length=500)


class ProofIn(Strict):
    transfer_id: UUID
    tx_hash: str = Field(max_length=80)


def _run(db: Session, work):
    try:
        body = work()
        db.commit()
        return body
    except RewardError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.detail) from exc


def _member(principal: Principal, db: Session) -> RewardSettings:
    """Members see Rewards only once it is live. Staff can preview their own empty account before that."""
    principal.require("rewards.read")
    settings = read_settings(db, principal.user.organization_id)
    if settings is None or not (settings.enabled or STAFF_ROLES.intersection(principal.roles)):
        raise HTTPException(404, "Maestro Rewards is not available yet")
    return settings


def _limit(name: str, principal: Principal, limit: int) -> None:
    if _limiter.hit(f"{name}:{principal.user.id}", limit=limit, window_seconds=60):
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")


@router.get("/rewards/overview")
def get_overview(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    settings = _member(principal, db)
    return _run(db, lambda: views.overview(db, principal.user, settings))


@router.get("/rewards/membership")
def get_membership(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _member(principal, db)
    return _run(db, lambda: views.membership(db, principal.user))


@router.get("/rewards/missions")
def get_missions(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    settings = _member(principal, db)
    return _run(db, lambda: views.missions(db, principal.user, settings))


@router.get("/rewards/catalog")
def get_catalog(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    settings = _member(principal, db)
    return _run(db, lambda: views.catalog(db, principal.user, settings))


@router.get("/rewards/loyalty-journey")
def get_journey(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _member(principal, db)
    return _run(db, lambda: views.journey(db, principal.user))


@router.get("/rewards/points-history")
def get_history(limit: int = 50, offset: int = 0, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _member(principal, db)
    return _run(db, lambda: views.history(db, principal.user, limit=limit, offset=offset))


@router.get("/rewards/lessons")
def get_lessons(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _member(principal, db)
    return _run(db, lambda: {"lessons": views.lessons(db, principal.user)})


@router.post("/rewards/lessons/{code}/answers")
def post_answers(code: str, payload: AnswersIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    settings = _member(principal, db)
    _limit("reward-lesson", principal, 5)
    return _run(db, lambda: views.answer_lesson(db, principal.user, settings, code, payload.answers))


@router.post("/rewards/redeem")
def post_redeem(payload: RedeemIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _member(principal, db)
    _limit("reward-redeem", principal, 10)
    return _run(
        db,
        lambda: views.redemption_card(store.redeem(db, principal.user, principal.roles, payload.item_id, payload.request_key, _client_ip(request))),
    )


@router.get("/admin/rewards/settings")
def get_settings_body(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.manage")
    return _run(db, lambda: admin.settings_body(db, admin.settings_for(db, principal.user)))


@router.post("/admin/rewards/settings")
def post_settings(payload: SettingsIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.manage")
    values = payload.model_dump(exclude_none=True)
    if values.get("include_history") is not None:
        principal.require("rewards.adjust")
    if values.get("enabled") is False:
        if len(values) > 1:
            raise HTTPException(400, "Switch Rewards off on its own, then save other settings")
        return _run(db, lambda: admin.switch_off(db, principal.user, _client_ip(request)))
    return _run(db, lambda: admin.save_settings(db, principal.user, values, _client_ip(request)))


@router.get("/admin/rewards/analytics")
def get_analytics(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.manage")
    return _run(db, lambda: admin.analytics(db, principal.user))


@router.get("/admin/rewards/users")
def get_users(search: str = "", limit: int = 50, offset: int = 0, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.manage")
    return _run(db, lambda: admin.users(db, principal.user, search, limit=limit, offset=offset))


@router.post("/admin/rewards/users/{user_id}/suspension")
def post_suspension(user_id: UUID, payload: SuspensionIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.adjust")
    return _run(db, lambda: admin.suspend(db, principal.user, user_id, payload.suspended, payload.reason, _client_ip(request)))


@router.get("/admin/rewards/transactions")
def get_transactions(
    user_id: UUID | None = None, limit: int = 50, offset: int = 0, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    principal.require("rewards.manage")
    return _run(db, lambda: admin.transactions(db, principal.user, user_id, limit=limit, offset=offset))


@router.post("/admin/rewards/transactions/{transaction_id}/reverse")
def post_reverse(transaction_id: UUID, payload: ReasonIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.adjust")
    return _run(db, lambda: admin.reverse(db, principal.user, transaction_id, payload.reason, _client_ip(request)))


@router.post("/admin/rewards/adjustments")
def post_adjustment(payload: AdjustmentIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.adjust")
    return _run(
        db, lambda: admin.adjust(db, principal.user, payload.user_id, payload.points, payload.reason, payload.request_key, _client_ip(request))
    )


@router.get("/admin/rewards/redemptions")
def get_redemptions(status: str = "", principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.manage")
    return _run(db, lambda: {"redemptions": admin.redemptions(db, principal.user, status)})


@router.post("/admin/rewards/redemptions/{redemption_id}/{action}")
def post_settle(
    redemption_id: UUID, action: str, payload: SettleIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    principal.require("rewards.adjust" if action == "cancel" else "rewards.manage")
    return _run(db, lambda: views.redemption_card(store.settle(db, principal.user, redemption_id, action, payload.note, _client_ip(request))))


@router.get("/admin/rewards/allocations")
def get_allocations(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.manage")
    return _run(db, lambda: {"allocations": admin.allocations(db, principal.user), "sources": store.FUNDING_SOURCES})


@router.post("/admin/rewards/allocations")
def post_allocation(payload: AllocationIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.adjust")

    def work():
        settings = admin.settings_for(db, principal.user)
        row = store.allocate(
            db, principal.user, settings, payload.amount_cents, payload.source_kind, payload.source_ref, payload.note, _client_ip(request)
        )
        return admin.row_body(row)

    return _run(db, work)


@router.post("/admin/rewards/payout-proofs")
def post_proof(payload: ProofIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.adjust")
    _limit("reward-proof", principal, 20)
    return _run(db, lambda: admin.add_payout_proof(db, principal.user, payload.transfer_id, payload.tx_hash, _client_ip(request)))


@router.get("/admin/rewards/reconciliation")
def get_reconciliation(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.manage")
    return _run(db, lambda: admin.reconciliation(db, principal.user))


@router.get("/admin/rewards/dry-run")
def get_dry_run(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.manage")
    return _run(db, lambda: engine.dry_run(db, admin.settings_for(db, principal.user)))


@router.get("/admin/rewards/export/{kind}")
def get_export(kind: str, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("rewards.manage")
    text = _run(db, lambda: admin.export_csv(db, principal.user, kind))
    return Response(text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="maestro-rewards-{kind}.csv"'})


def _config_routes(kind: str, model: type[BaseModel]) -> None:
    @router.get(f"/admin/rewards/{kind}", name=f"list_reward_{kind}")
    def list_rows(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
        principal.require("rewards.manage")
        return _run(db, lambda: {kind: admin.list_rows(db, principal.user, kind)})

    @router.post(f"/admin/rewards/{kind}", name=f"save_reward_{kind}")
    def save_row(payload: model, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):  # type: ignore[valid-type]
        principal.require("rewards.manage")
        values = payload.model_dump()
        row_id = values.pop("id", None)
        return _run(db, lambda: admin.save_row(db, principal.user, kind, row_id, values, _client_ip(request)))


for _kind, _model in {
    "rules": RuleIn,
    "tiers": TierIn,
    "milestones": MilestoneIn,
    "missions": MissionIn,
    "catalog": CatalogIn,
    "campaigns": CampaignIn,
}.items():
    _config_routes(_kind, _model)
