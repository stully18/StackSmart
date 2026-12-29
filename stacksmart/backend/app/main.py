import os
from contextlib import asynccontextmanager
from typing import Any, Dict, List
from uuid import UUID

import psycopg
from anyio import CapacityLimiter, to_thread
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.services.optimization_engine import calculate_optimization_path
from app.models.schemas import (
    DeleteAccountRequest,
    EventRequest,
    FeedbackRequest,
    FinancialProfile,
    FinancialProfileInput,
    MeResponse,
    MultiLoanOptimizationRequest,
    MultiLoanOptimizationResult,
    OptimizationRequest,
    OptimizationResult,
    SavedLoan,
    SavedLoanInput,
    SavedPlan,
    UsernameRequest,
)
from app.services import account_service, ai_financial_planner, db, loan_service, plan_service
from app.services import investment_planner
from app.services import multi_loan_optimizer
from app.middleware.auth import verify_scheduler, verify_user_token
from app.middleware.limits import BodySizeLimitMiddleware, limit_public_requests

# Slow outside calls on public routes get one thread each. Extra requests wait
# without holding a thread, then use the cached answer, so a slow provider
# cannot use up the thread pool that every other route depends on.
YAHOO_THREAD = CapacityLimiter(1)
ALPHA_VANTAGE_THREAD = CapacityLimiter(1)

# AI generations have their own threads, so stuck ones cannot take those of
# other routes. This is not a quota: a request over the number waits its turn
# and is never refused. A generation can take 65 seconds plus saving, and the
# browser gives up at 120, so anything queued behind a full set of slow ones may
# be too late. The number is therefore high, which is cheap: the threads only
# wait on the network and hold no database connection while they do.
AI_GENERATION_THREADS = CapacityLimiter(64)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    db.close_pool()


app = FastAPI(
    title="StackSmart API",
    description="API for optimizing financial decisions: debt repayment vs investing",
    version="1.0.0",
    lifespan=lifespan,
)

# Routes whose 422 responses are one plain sentence.
SAVED_DATA_PATHS = ("/api/me", "/api/profile", "/api/loans", "/api/plans", "/api/events", "/api/feedback")


@app.exception_handler(RequestValidationError)
async def planning_validation_error_handler(request: Request, exc: RequestValidationError):
    if request.url.path == "/api/plan/generate":
        # Do not echo financial inputs, NaN, or infinity into JSON validation errors.
        return JSONResponse(status_code=422, content={"detail": "Enter a valid monthly amount, choose a risk level, and keep the optional goal under 500 characters."})
    if request.url.path == "/api/me/username":
        return JSONResponse(status_code=422, content={"detail": "Usernames need 3 to 20 letters, numbers or underscores."})
    if request.url.path.startswith(SAVED_DATA_PATHS):
        fields = sorted({
            error["loc"][1] for error in exc.errors()
            if error["type"] != "extra_forbidden" and len(error["loc"]) > 1 and isinstance(error["loc"][1], str)
        })
        detail = f"Check these fields: {', '.join(fields)}." if fields else "The request is not valid."
        return JSONResponse(status_code=422, content={"detail": detail})
    # FastAPI's default also returns the submitted values, which fails on NaN and infinity.
    errors = [{"type": error["type"], "loc": error["loc"], "msg": error["msg"]} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(account_service.AccountGoneError)
async def account_gone_handler(_request: Request, _exc: account_service.AccountGoneError):
    return JSONResponse(status_code=401, content={"detail": "This account no longer exists."})


@app.exception_handler(db.DatabaseNotConfiguredError)
@app.exception_handler(psycopg.Error)
async def database_error_handler(request: Request, exc: Exception):
    # Log the kind of error only; database messages can quote the submitted values.
    print(f"[ERROR] Database error on {request.method} {request.url.path}: {type(exc).__name__}")
    if isinstance(exc, (psycopg.OperationalError, db.DatabaseNotConfiguredError)):
        return JSONResponse(status_code=503, content={"detail": "StackSmart could not reach its database. Please try again shortly."})
    return JSONResponse(status_code=500, content={"detail": "An internal error occurred."})


# CORS for Next.js frontend
_cors_origins = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://localhost:3002",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:3001",
    "http://127.0.0.1:3002",
    "https://stacksmart.dev",
    "https://www.stacksmart.dev",
    "https://frat-finance.vercel.app",
    "https://stacksmart-shanes-projects-0e41aad5.vercel.app",
    "https://stacksmart-git-main-shanes-projects-0e41aad5.vercel.app",
]
_frontend_url = os.getenv("FRONTEND_URL")
if _frontend_url:
    _cors_origins.append(_frontend_url)

# CORS is added last so it wraps this one and a 413 still reaches the browser.
app.add_middleware(BodySizeLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/")
async def root():
    return {
        "message": "StackSmart API",
        "version": "1.0.0",
        "endpoints": {
            "health": "/health",
            "optimize": "/api/optimize"
        }
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "stacksmart-api",
        "version": "1.0.0",
        "environment": os.getenv("VERCEL_ENV", os.getenv("ENVIRONMENT", "local")),
        "dependencies": {
            "database_configured": bool(os.getenv("DATABASE_URL")),
            "auth_configured": bool(os.getenv("NEON_AUTH_BASE_URL")),
            "market_data_configured": bool(os.getenv("ALPHA_VANTAGE_API_KEY")),
            "jobs_configured": bool(os.getenv("CRON_SECRET")),
        },
    }


@app.post("/api/optimize", response_model=OptimizationResult, dependencies=[Depends(limit_public_requests)])
def optimize_financial_path(request: OptimizationRequest):
    """
    Calculate optimal financial path: debt repayment vs investing.

    This endpoint compares two scenarios:
    1. Paying extra toward student loans
    2. Investing spare cash in the market

    Returns the recommendation with projected net worth for both paths.
    """
    try:
        result = calculate_optimization_path(
            loan_data=request.loan,
            market_assumptions=request.market_assumptions,
            monthly_budget=request.monthly_budget,
            months_until_graduation=request.months_until_graduation
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid input: {str(e)}")
    except Exception as e:
        print(f"[ERROR] Optimization failed: {str(e)}")
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@app.post(
    "/api/optimize-multi-loan", response_model=MultiLoanOptimizationResult, dependencies=[Depends(limit_public_requests)]
)
def optimize_multi_loan(request: MultiLoanOptimizationRequest):
    """
    Optimize allocation across multiple loans vs investing.

    Uses debt avalanche method (highest interest rate first) and compares
    against expected market returns to recommend pay debts vs invest.

    Returns:
    - Overall recommendation (pay_debts or invest)
    - Prioritized debt payoff plan (1st, 2nd, 3rd priority)
    - Investment allocations (if recommending invest)
    - Net worth projections
    - Clear reasoning for recommendations
    """
    try:
        print(f"[DEBUG] Multi-loan optimization: {len(request.loans)} loans")

        result = multi_loan_optimizer.calculate_multi_loan_optimization(
            loans=request.loans,
            monthly_budget=request.monthly_budget,
            market_assumptions=request.market_assumptions,
            months_until_graduation=request.months_until_graduation
        )

        print(f"[DEBUG] Recommendation: {result.overall_recommendation}, Confidence: {result.confidence_score}")
        return result
    except ValueError as e:
        print(f"[ERROR] Validation error: {str(e)}")
        raise HTTPException(status_code=400, detail=f"Invalid input: {str(e)}")
    except Exception as e:
        print(f"[ERROR] Optimization failed: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="An internal error occurred.")


# ============= Investment Planning Endpoints =============

class CreateInvestmentPlanRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    total_portfolio_value: float = Field(le=1e12)
    risk_tolerance: int  # 1-10
    monthly_contribution: float = Field(default=0, ge=0, le=1e9)


@app.post("/api/investments/create-plan", dependencies=[Depends(limit_public_requests)])
async def create_investment_plan(request: CreateInvestmentPlanRequest):
    """
    Generate a personalized investment plan based on portfolio value and risk tolerance.

    Risk Tolerance Scale:
    - 1-3: Conservative (40% stocks, 50% bonds, 10% cash)
    - 4-6: Moderate (60% stocks, 30% bonds, 10% cash)
    - 7-10: Aggressive (80% stocks, 15% bonds, 5% cash)

    Returns specific ETF recommendations with dollar amounts and expected returns.
    """
    try:
        if not 1 <= request.risk_tolerance <= 10:
            raise HTTPException(status_code=400, detail="Risk tolerance must be between 1 and 10")

        if request.total_portfolio_value < 0:
            raise HTTPException(status_code=400, detail="Portfolio value must be positive")

        print(f"[DEBUG] Creating investment plan with risk tolerance {request.risk_tolerance}")

        plan = await to_thread.run_sync(
            investment_planner.generate_investment_plan,
            request.total_portfolio_value,
            request.risk_tolerance,
            request.monthly_contribution,
            limiter=ALPHA_VANTAGE_THREAD,
        )

        print(f"[DEBUG] Plan created - {plan['risk_profile']} profile with {len(plan['recommendations'])} recommendations")
        return plan
    except HTTPException:
        raise
    except Exception as e:
        print(f"[ERROR] Investment plan creation failed: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="An internal error occurred.")


# ============= Market Data Endpoints =============

from app.services import market_data_fetcher

@app.get("/api/market/voo-live", dependencies=[Depends(limit_public_requests)])
async def get_voo_live_data():
    """
    Get live VOO (S&P 500 ETF) market data.

    Returns:
    - Current price
    - Today's change percentage
    - YTD return
    - 1-year return
    - 5-year average return
    - Data source (Alpha Vantage or Yahoo Finance)
    - Last updated timestamp

    Free tier: Uses Yahoo Finance (no API key needed) with Alpha Vantage fallback.
    """
    try:
        print("[DEBUG] Fetching live VOO market data...")
        data = await to_thread.run_sync(market_data_fetcher.get_voo_live_data, limiter=YAHOO_THREAD)
        print("[INFO] VOO live data fetched")
        return data
    except Exception as e:
        print(f"[ERROR] VOO live data fetch failed: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="An internal error occurred.")


# ============= Personalized Financial Plan Endpoints =============

from app.models.schemas import PersonalizedPlanRequest, PersonalizedPlanResult, SimplePlanRequest


@app.post("/api/plan/generate", response_model=PersonalizedPlanResult)
async def generate_financial_plan(
    request: SimplePlanRequest,
    user_id: str = Depends(verify_user_token),
):
    """Generate a plan and save it with its allocations. There is no application quota."""
    # Only use the supplied amount, risk, and optional goal; never load hidden profile data.
    planning_request = PersonalizedPlanRequest(**request.model_dump(exclude_none=True))
    return await to_thread.run_sync(
        _generate_and_save_plan, user_id, request, planning_request, limiter=AI_GENERATION_THREADS
    )


def _generate_and_save_plan(
    user_id: str, request: SimplePlanRequest, planning_request: PersonalizedPlanRequest
) -> PersonalizedPlanResult:
    """The whole generation, in one thread. The plan row is created here, once
    the request has its turn, so a queued request is never an old pending row."""
    model = ai_financial_planner.DEFAULT_AI_MODEL
    plan_id = None
    try:
        plan_id = plan_service.start_plan(user_id, request, model)
        print(f"[DEBUG] Generating AI plan model={model}")
        plan = ai_financial_planner.generate_ai_financial_plan(planning_request)
        plan_service.complete_plan(user_id, plan_id, plan)
        plan.plan_id = plan_id
        return plan
    except account_service.AccountGoneError:
        raise
    except Exception as e:
        print(f"[ERROR] AI plan generation failed: {type(e).__name__}")
        is_known = isinstance(e, ai_financial_planner.AIPlanError)
        if plan_id:
            try:
                plan_service.fail_plan(user_id, plan_id, e.category if is_known else "generation_failed")
            except Exception as release_error:
                print(f"[WARN] Failed to finalize generation metadata: {type(release_error).__name__}")
        if is_known:
            raise HTTPException(status_code=e.status_code, detail=str(e))
        raise HTTPException(status_code=500, detail="AI plan generation is unavailable right now. Please try again later.")


@app.get("/api/plan/generate/status")
def get_financial_plan_generation_status(user_id: str = Depends(verify_user_token)):
    """Report bounded generation metadata; generating remains unlimited."""
    return plan_service.get_generation_status(user_id)


# ============= Account and Saved Data Endpoints =============
# These are plain functions, so FastAPI runs their database calls in its thread
# pool. The user ID always comes from the verified token.

DELETED = {"deleted": True}
RECORDED = {"recorded": True}


@app.get("/api/me", response_model=MeResponse)
def get_me(user_id: str = Depends(verify_user_token)):
    me = account_service.get_me(user_id)
    plan_service.expire_abandoned_plans(user_id)
    return me


@app.put("/api/me/username", response_model=MeResponse)
def choose_username(request: UsernameRequest, user_id: str = Depends(verify_user_token)):
    try:
        return account_service.set_username(user_id, request.username)
    except account_service.UsernameTakenError:
        raise HTTPException(status_code=409, detail="That username is taken.") from None


@app.delete("/api/me")
def delete_me(request: DeleteAccountRequest, user_id: str = Depends(verify_user_token)) -> Dict[str, bool]:
    """Delete the account and its data. Safe to call again if a call fails.

    The browser names the account it is showing: a stale tab may hold a newer
    sign-in's token, and must not delete that other account."""
    if str(request.user_id) != user_id:
        raise HTTPException(status_code=409, detail="You are signed in to a different account. Reload the page and try again.")
    account_service.delete_account(user_id)
    return DELETED


@app.get("/api/profile", response_model=FinancialProfile)
def get_profile(user_id: str = Depends(verify_user_token)):
    return account_service.get_profile(user_id)


@app.put("/api/profile", response_model=FinancialProfile)
def save_profile(request: FinancialProfileInput, user_id: str = Depends(verify_user_token)):
    return account_service.save_profile(user_id, request)


@app.get("/api/loans", response_model=Dict[str, List[SavedLoan]])
def list_loans(user_id: str = Depends(verify_user_token)):
    return {"loans": loan_service.list_loans(user_id)}


@app.put("/api/loans/{loan_id}", response_model=SavedLoan)
def save_loan(loan_id: UUID, request: SavedLoanInput, user_id: str = Depends(verify_user_token)):
    loan = loan_service.save_loan(user_id, loan_id, request)
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found.")
    return loan


@app.delete("/api/loans/{loan_id}")
def delete_loan(loan_id: UUID, user_id: str = Depends(verify_user_token)) -> Dict[str, bool]:
    if not loan_service.delete_loan(user_id, loan_id):
        raise HTTPException(status_code=404, detail="Loan not found.")
    return DELETED


@app.get("/api/plans", response_model=Dict[str, List[SavedPlan]])
def list_plans(user_id: str = Depends(verify_user_token)):
    return {"plans": plan_service.list_plans(user_id)}


@app.get("/api/plans/{plan_id}", response_model=SavedPlan)
def get_plan(plan_id: UUID, user_id: str = Depends(verify_user_token)):
    plan = plan_service.get_plan(user_id, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found.")
    return plan


@app.delete("/api/plans/{plan_id}")
def delete_plan(plan_id: UUID, user_id: str = Depends(verify_user_token)) -> Dict[str, bool]:
    if not plan_service.delete_plan(user_id, plan_id):
        raise HTTPException(status_code=404, detail="Plan not found.")
    return DELETED


@app.post("/api/events", status_code=201)
def log_event(request: EventRequest, user_id: str = Depends(verify_user_token)) -> Dict[str, bool]:
    account_service.log_event(user_id, request.event_type)
    return RECORDED


@app.post("/api/feedback", status_code=201)
def save_feedback(request: FeedbackRequest, user_id: str = Depends(verify_user_token)) -> Dict[str, bool]:
    account_service.save_feedback(user_id, request)
    return RECORDED


@app.get("/api/admin/stats")
def get_admin_stats(user_id: str = Depends(verify_user_token)) -> Dict[str, Any]:
    """Site totals. The role is checked in the database on every request."""
    stats = account_service.get_admin_stats(user_id)
    if stats is None:
        raise HTTPException(status_code=403, detail="Admin access required.")
    return stats


# ============= Stock of the Day Endpoints =============

from app.services import stock_of_the_day_query_service


@app.get("/api/stock-of-the-day")
def get_stock_of_the_day(user_id: str = Depends(verify_user_token)):
    """
    Get the most recent Stock of the Day pick, with full factor breakdown
    (per-factor raw value, z-score, weight, weighted contribution).

    Educational tool, not investment advice.
    """
    try:
        pick = stock_of_the_day_query_service.get_latest_pick()
        if pick is None:
            raise HTTPException(status_code=404, detail="No stock of the day pick available yet")
        return pick
    except HTTPException:
        raise
    except Exception as e:
        print(f"[ERROR] Stock of the day fetch failed: {str(e)}")
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@app.get("/api/stock-of-the-day/history")
def get_stock_of_the_day_history(days: int = 30, user_id: str = Depends(verify_user_token)):
    """
    Get the most recent `days` Stock of the Day picks (default 30), newest first.
    """
    try:
        if not 1 <= days <= 365:
            raise HTTPException(status_code=400, detail="days must be between 1 and 365")
        picks = stock_of_the_day_query_service.get_pick_history(days)
        return {"picks": picks}
    except HTTPException:
        raise
    except Exception as e:
        print(f"[ERROR] Stock of the day history fetch failed: {str(e)}")
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@app.get("/api/stock-of-the-day/performance")
def get_stock_of_the_day_performance(days: int = 90, user_id: str = Depends(verify_user_token)):
    """
    Get backtest performance data: per-pick 1d/5d/20d returns vs SPY, plus
    aggregate win-rate and average-return stats for each window.
    """
    try:
        if not 1 <= days <= 365:
            raise HTTPException(status_code=400, detail="days must be between 1 and 365")
        records = stock_of_the_day_query_service.get_performance_history(days)
        summary = stock_of_the_day_query_service.get_performance_summary(records)
        return {"performance": records, "summary": summary}
    except HTTPException:
        raise
    except Exception as e:
        print(f"[ERROR] Stock of the day performance fetch failed: {str(e)}")
        raise HTTPException(status_code=500, detail="An internal error occurred.")


# ============= Scheduled Jobs =============
# Called by Vercel Schedules (see vercel.json). Plain functions, so each job
# runs in a worker thread. Both are safe to call again. A failure returns 500,
# which marks the run as failed in Vercel.

@app.get("/api/jobs/morning-pick", dependencies=[Depends(verify_scheduler)], include_in_schema=False)
def run_morning_pick() -> Dict[str, Any]:
    from app.jobs import morning_pick_job

    try:
        pick = morning_pick_job.run()
    except morning_pick_job.MorningPickJobError as e:
        print(f"[ERROR] Morning pick job failed: {str(e)}")
        raise HTTPException(status_code=500, detail="The morning pick job failed.") from None
    return {"ran": pick is not None}


@app.get("/api/jobs/eod-backfill", dependencies=[Depends(verify_scheduler)], include_in_schema=False)
def run_eod_backfill() -> Dict[str, Any]:
    from app.jobs import eod_backfill_job

    return {"picks_updated": eod_backfill_job.run()}
