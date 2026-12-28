import os
from contextlib import asynccontextmanager
from typing import Any, Dict, List
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.services.optimization_engine import calculate_optimization_path
from app.models.schemas import (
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
from app.middleware.auth import verify_user_token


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

# Routes whose 422 responses are one plain sentence. The default handler echoes
# the submitted values, which here are personal financial data.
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
    return await request_validation_exception_handler(request, exc)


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
        "environment": os.getenv("RAILWAY_ENVIRONMENT_NAME", os.getenv("ENVIRONMENT", "local")),
        "dependencies": {
            "database_configured": bool(os.getenv("DATABASE_URL")),
            "auth_configured": bool(os.getenv("NEON_AUTH_BASE_URL")),
            "market_data_configured": bool(os.getenv("ALPHA_VANTAGE_API_KEY")),
        },
    }


@app.post("/api/optimize", response_model=OptimizationResult)
async def optimize_financial_path(request: OptimizationRequest):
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


@app.post("/api/optimize-multi-loan", response_model=MultiLoanOptimizationResult)
async def optimize_multi_loan(request: MultiLoanOptimizationRequest):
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
    total_portfolio_value: float
    risk_tolerance: int  # 1-10
    monthly_contribution: float = 0


@app.post("/api/investments/create-plan")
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

        plan = investment_planner.generate_investment_plan(
            request.total_portfolio_value,
            request.risk_tolerance,
            request.monthly_contribution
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

from app.services import market_data_service, market_data_fetcher, personalized_planner

class GetMarketDataRequest(BaseModel):
    ticker: str

class GetMultipleMarketDataRequest(BaseModel):
    tickers: list


@app.post("/api/market/quote")
async def get_stock_quote(request: GetMarketDataRequest):
    """
    Get current stock/ETF price and daily change.

    Example: {"ticker": "VOO"}
    """
    try:
        quote = market_data_service.get_stock_quote(request.ticker.upper())
        return quote
    except Exception as e:
        print(f"[ERROR] Stock quote fetch failed: {str(e)}")
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@app.post("/api/market/etf-details")
async def get_etf_details(request: GetMarketDataRequest):
    """
    Get comprehensive ETF data: price, returns, dividend yield, expense ratio.

    Perfect for displaying complete investment information.
    """
    try:
        print(f"[DEBUG] Fetching market data for {request.ticker}...")
        details = market_data_service.get_etf_details(request.ticker.upper())
        print("[INFO] ETF details fetched")
        return details
    except Exception as e:
        print(f"[ERROR] Market data fetch failed: {str(e)}")
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@app.post("/api/market/batch-etf-data")
async def get_multiple_etf_data(request: GetMultipleMarketDataRequest):
    """
    Batch fetch market data for multiple ETFs.

    Example: {"tickers": ["VOO", "VXUS", "BND"]}

    Returns dict with ticker as key and full details as value.
    """
    try:
        print(f"[DEBUG] Fetching batch market data for {len(request.tickers)} tickers...")
        data = market_data_service.get_multiple_etf_data(request.tickers)
        print(f"[DEBUG] Batch fetch complete")
        return data
    except Exception as e:
        print(f"[ERROR] Batch market data fetch failed: {str(e)}")
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@app.get("/api/market/voo-live")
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
        data = market_data_fetcher.get_voo_live_data()
        print("[INFO] VOO live data fetched")
        return data
    except Exception as e:
        print(f"[ERROR] VOO live data fetch failed: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@app.get("/api/market/sp500-performance")
async def get_sp500_performance():
    """
    Get S&P 500 index performance data.

    Returns:
    - 1-year return
    - Historical average return
    - Last updated timestamp
    """
    try:
        print("[DEBUG] Fetching S&P 500 performance data...")
        data = market_data_fetcher.get_sp500_performance()
        print("[INFO] S&P 500 performance data fetched")
        return data
    except Exception as e:
        print(f"[ERROR] S&P 500 performance fetch failed: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@app.get("/api/market/etf/{ticker}")
async def get_etf_data(ticker: str):
    """
    Get detailed market data for a specific ETF.

    Returns:
    - Current price
    - YTD and 1-year returns
    - Expense ratio
    - Category and description
    """
    try:
        print(f"[DEBUG] Fetching market data for {ticker}...")
        data = market_data_fetcher.get_etf_details(ticker.upper())
        print(f"[INFO] ETF data fetched for {ticker}")
        return data
    except Exception as e:
        print(f"[ERROR] ETF data fetch failed for {ticker}: {str(e)}")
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
    model = ai_financial_planner.DEFAULT_AI_MODEL
    plan_id = None
    try:
        plan_id = await run_in_threadpool(plan_service.start_plan, user_id, request, model)
        print(f"[DEBUG] Generating AI plan model={model}")

        plan = await run_in_threadpool(ai_financial_planner.generate_ai_financial_plan, planning_request)

        await run_in_threadpool(plan_service.complete_plan, user_id, plan_id, plan)
        plan.plan_id = plan_id
        return plan
    except account_service.AccountGoneError:
        raise
    except Exception as e:
        print(f"[ERROR] AI plan generation failed: {type(e).__name__}")
        is_known = isinstance(e, ai_financial_planner.AIPlanError)
        if plan_id:
            try:
                await run_in_threadpool(
                    plan_service.fail_plan, user_id, plan_id, e.category if is_known else "generation_failed"
                )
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
    return account_service.get_me(user_id)


@app.put("/api/me/username", response_model=MeResponse)
def choose_username(request: UsernameRequest, user_id: str = Depends(verify_user_token)):
    try:
        return account_service.set_username(user_id, request.username)
    except account_service.UsernameTakenError:
        raise HTTPException(status_code=409, detail="That username is taken.") from None


@app.delete("/api/me")
def delete_me(user_id: str = Depends(verify_user_token)) -> Dict[str, bool]:
    """Delete the account and its data. Safe to call again if a call fails."""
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
async def get_stock_of_the_day(user_id: str = Depends(verify_user_token)):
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
async def get_stock_of_the_day_history(days: int = 30, user_id: str = Depends(verify_user_token)):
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
async def get_stock_of_the_day_performance(days: int = 90, user_id: str = Depends(verify_user_token)):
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
