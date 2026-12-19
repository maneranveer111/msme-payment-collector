from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.interest_rate import InterestRate
from app.models.user import User
from app.schemas.rate import InterestRateResponse

router = APIRouter(tags=["interest-rates"])


@router.get("/interest-rates", response_model=list[InterestRateResponse])
def list_interest_rates(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InterestRate]:
    return list(
        db.execute(
            select(InterestRate).order_by(InterestRate.effective_from.asc())
        )
        .scalars()
        .all()
    )
