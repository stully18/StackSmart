from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
from typing import List, Optional, Literal
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from uuid import UUID


class LoanType(str, Enum):
    STUDENT_LOAN = "student_loan"
    CAR_LOAN = "car_loan"
    CREDIT_CARD = "credit_card"
    PERSONAL_LOAN = "personal_loan"
    OTHER = "other"


class LoanData(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    loan_type: LoanType = Field(default=LoanType.STUDENT_LOAN, description="Type of loan")
    loan_name: str = Field(default="Student Loan", max_length=120, description="Name of the loan")
    principal: float = Field(..., gt=0, le=1e12, description="Loan principal amount / amount owed")
    interest_rate: float = Field(..., ge=0, le=1, description="Annual interest rate as decimal (e.g., 0.09)")
    minimum_payment: float = Field(..., gt=0, le=1e9, description="Minimum monthly payment")
    term_months: Optional[int] = Field(default=None, gt=0, le=1200, description="Loan term in months (optional)")


class MarketAssumptions(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    expected_annual_return: float = Field(default=0.10, ge=0, le=1, description="Expected annual return as decimal")
    volatility: float = Field(default=0.15, ge=0, le=1, description="Standard deviation of returns")
    risk_free_rate: float = Field(default=0.04, ge=0, le=1, description="Risk-free rate")


class MonthlyBreakdown(BaseModel):
    month: int
    debt_path_net_worth: float
    invest_path_net_worth: float
    debt_path_loan_balance: float
    invest_path_loan_balance: float
    invest_path_portfolio_value: float


class InvestmentAllocation(BaseModel):
    name: str
    ticker: str
    percentage: float
    monthly_amount: float
    description: str
    risk_level: str  # 'low', 'medium', 'high'


class OptimizationResult(BaseModel):
    recommendation: str  # 'pay_debt' or 'invest'
    net_worth_debt_path: float
    net_worth_invest_path: float
    monthly_breakdown: List[MonthlyBreakdown]
    crossover_month: Optional[int] = None
    confidence_score: float
    investment_allocations: Optional[List[InvestmentAllocation]] = None
    investment_strategy: Optional[str] = None


class OptimizationRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    loan: LoanData
    monthly_budget: float = Field(..., gt=0, le=1e9, description="Monthly spare cash available")
    months_until_graduation: int = Field(default=48, gt=0, le=120, description="Months until graduation")
    market_assumptions: MarketAssumptions = Field(default_factory=MarketAssumptions)


# ============= Multi-Loan Models =============

class DebtRecommendation(BaseModel):
    loan_name: str
    loan_type: str
    priority: int  # 1 = highest priority
    interest_rate: float  # Annual rate as decimal
    recommended_extra_payment: float
    reason: str
    guaranteed_return: float  # Interest rate shown as guaranteed return percentage


class MultiLoanOptimizationRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    loans: List[LoanData] = Field(..., min_length=1, max_length=50, description="List of all loans")
    monthly_budget: float = Field(..., gt=0, le=1e9, description="Total spare cash per month")
    months_until_graduation: int = Field(default=60, gt=0, le=120, description="Timeline for projections only (default: 60 months = 5 years)")
    market_assumptions: MarketAssumptions = Field(default_factory=MarketAssumptions)


class MultiLoanOptimizationResult(BaseModel):
    overall_recommendation: str  # "pay_debts" or "invest"
    debt_priorities: List[DebtRecommendation]  # Ordered by priority
    investment_recommendation: Optional[List[InvestmentAllocation]] = None
    net_worth_projection: dict
    reasoning: List[str]
    confidence_score: float


# ============= Personalized Financial Plan Models =============

class RiskTolerance(str, Enum):
    CONSERVATIVE = "conservative"  # Low risk, stable returns
    MODERATE = "moderate"  # Balanced risk/reward
    AGGRESSIVE = "aggressive"  # High risk, high potential returns

class FinancialGoal(str, Enum):
    WEALTH_BUILDING = "wealth_building"  # Long-term growth
    INCOME_GENERATION = "income_generation"  # Dividend income
    CAPITAL_PRESERVATION = "capital_preservation"  # Protect what you have
    DEBT_FREEDOM = "debt_freedom"  # Eliminate debt first

class ETFAllocation(BaseModel):
    ticker: str
    name: str
    category: str  # "US Stocks", "International Stocks", "Bonds", "REITs", etc.
    percentage: float
    monthly_amount: float
    current_price: float
    ytd_return: Optional[float] = None
    one_year_return: Optional[float] = None
    expense_ratio: float
    description: str
    risk_level: str

class ProjectionPoint(BaseModel):
    months: int
    balance: float
    contributions: float
    growth: float


class InvestmentProjection(BaseModel):
    annual_rate_percent: float
    monthly_amount: float
    milestones: List[ProjectionPoint]
    series: List[ProjectionPoint] = Field(default_factory=list)
    goal_amount: Optional[float] = None
    goal_months: Optional[int] = None
    goal_point: Optional[ProjectionPoint] = None
    shortfall: Optional[float] = None
    required_monthly_amount: Optional[float] = None
    months_to_goal: Optional[int] = None
    parsing_note: Optional[str] = None
    maximum_months: int
    assumptions: str


class SimplePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    monthly_investment_amount: float = Field(ge=0.01, le=1e9)
    risk_tolerance: RiskTolerance
    goal: Optional[str] = Field(default=None, max_length=500)

    @field_validator("monthly_investment_amount")
    @classmethod
    def whole_cents(cls, value):
        # The database stores cents, so generate from the same amount.
        return float(Decimal(str(value)).quantize(Decimal("0.01"), ROUND_HALF_UP))

    @field_validator("goal")
    @classmethod
    def normalize_goal(cls, value):
        # Postgres text cannot hold NUL characters.
        return value.replace("\x00", "").strip() or None if value is not None else None


class SavingsRecommendation(BaseModel):
    name: str
    monthly_amount: float
    reason: str
    risk_note: str


class PlanningLoanData(LoanData):
    """Bounded finite inputs for AI planning without changing other loan tools."""
    model_config = ConfigDict(allow_inf_nan=False)
    loan_name: str = Field(default="Loan", min_length=1, max_length=120)
    principal: float = Field(ge=0, le=1e12)
    minimum_payment: float = Field(ge=0, le=1e9)
    term_months: Optional[int] = Field(default=None, gt=0, le=1200)


class ExistingHolding(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    ticker: str = Field(pattern=r"^[A-Z][A-Z0-9.-]{0,9}$")
    current_value: float = Field(ge=0, le=1e12)

    @field_validator("ticker", mode="before")
    @classmethod
    def normalize_ticker(cls, value):
        return value.strip().upper() if isinstance(value, str) else value


class LiquidityNeed(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    amount: float = Field(gt=0, le=1e12)
    months_until_needed: int = Field(ge=0, le=600, strict=True)
    purpose: str = Field(min_length=1, max_length=160)


class PersonalizedPlanRequest(BaseModel):
    goal: Optional[str] = Field(default=None, max_length=500)
    model_config = ConfigDict(allow_inf_nan=False)
    existing_holdings: List[ExistingHolding] = Field(default_factory=list, max_length=20)
    liquidity_needs: List[LiquidityNeed] = Field(default_factory=list, max_length=10)
    monthly_investment_amount: float = Field(..., gt=0, le=1e9, description="Amount available to invest monthly")
    risk_tolerance: RiskTolerance = Field(default=RiskTolerance.MODERATE, description="Risk tolerance level")
    financial_goal: FinancialGoal = Field(default=FinancialGoal.WEALTH_BUILDING, description="Primary financial goal")
    time_horizon_years: int = Field(default=10, gt=0, le=50, description="Investment time horizon in years")
    current_savings: float = Field(default=0.0, ge=0, le=1e12, description="Current savings/investment balance")
    has_emergency_fund: bool = Field(default=False, description="Whether user has 3-6 months emergency fund")
    # Paycheck allocation fields (all optional — enables waterfall mode when monthly_gross_income is set)
    monthly_gross_income: Optional[float] = Field(default=None, ge=0, description="Monthly gross income (enables paycheck allocation mode)")
    monthly_expenses: Optional[float] = Field(default=None, ge=0, description="Monthly living expenses for emergency fund target calculation")
    employer_401k_match_percent: Optional[float] = Field(default=None, ge=0, le=100, description="Employer matches up to X% of salary (e.g. 5 = 5%)")
    include_roth_ira: bool = Field(default=False, description="Allocate to Roth IRA before brokerage")
    current_emergency_fund: float = Field(default=0.0, ge=0, description="Current emergency fund balance")
    emergency_fund_months_target: int = Field(default=3, ge=1, le=12, description="Target months of expenses in emergency fund")
    # AI planner inputs (loans + optional extra factors)
    loans: List[PlanningLoanData] = Field(default_factory=list, max_length=50, description="User loans to consider in the plan")
    age: Optional[int] = Field(default=None, ge=13, le=100, description="User age, if provided")
    tax_filing_status: Optional[str] = Field(default=None, max_length=64, description="Optional tax filing status")
    notes: Optional[str] = Field(default=None, max_length=1000, description="Optional user-provided planning context")

    @model_validator(mode="after")
    def check_holdings_balance(self):
        if sum(holding.current_value for holding in self.existing_holdings) > self.current_savings + .01:
            raise ValueError("Existing holdings are included in current_savings and cannot exceed it")
        return self

class AdvisorCard(BaseModel):
    title: str
    priority: int = Field(..., ge=1, le=8)
    category: str = Field(..., description="investing | etf_allocation | satellite_stock | debt | emergency_fund | cashflow | goal | assumptions")
    recommendation: str
    rationale: str
    action_items: List[str] = Field(default_factory=list)
    monthly_amount: Optional[float] = None
    confidence: Optional[str] = Field(default=None, description="high | medium | low")


class MonthlyActionPlan(BaseModel):
    available_monthly_amount: Optional[float] = None
    etf_investing_amount: Optional[float] = None
    debt_extra_payment_amount: Optional[float] = None
    emergency_fund_amount: Optional[float] = None
    notes: List[str] = Field(default_factory=list)
    liquidity_savings_amount: float = 0.0


class SatelliteStockIdea(BaseModel):
    sector: Optional[str] = None
    as_of: Optional[str] = None
    supporting_context: Optional[str] = None
    ticker: str
    name: str
    # Generated research ideas always have zero budget allocation.
    allocation_percent: float = Field(..., ge=0)
    monthly_amount: float = Field(..., ge=0)
    reason: str
    risk_note: str


class AdvisorAssumptions(BaseModel):
    confidence: str = Field(..., description="high | medium | low")
    data_used: List[str] = Field(default_factory=list)
    missing_data: List[str] = Field(default_factory=list)
    caveats: List[str] = Field(default_factory=list)


class PersonalizedPlanResult(BaseModel):
    plan_id: Optional[UUID] = None
    projection: Optional[InvestmentProjection] = None
    savings_recommendation: Optional[SavingsRecommendation] = None
    ai_model: Optional[str] = None
    portfolio_name: str
    risk_profile: str
    target_allocation: List[ETFAllocation]
    monthly_investment_breakdown: dict
    projected_value_1yr: float
    projected_value_5yr: float
    projected_value_10yr: float
    projected_value_20yr: float
    projected_value_30yr: float
    expected_annual_return: float
    portfolio_expense_ratio: float
    rebalancing_frequency: str
    reasoning: List[str]
    next_steps: List[str]
    warnings: Optional[List[str]] = None
    paycheck_breakdown: Optional[dict] = None
    months_to_emergency_fund: Optional[int] = None
    advisor_summary: Optional[str] = None
    advisor_cards: List[AdvisorCard] = Field(default_factory=list)
    monthly_action_plan: Optional[MonthlyActionPlan] = None
    satellite_stock_ideas: List[SatelliteStockIdea] = Field(default_factory=list)
    stock_idea_status: Literal["available", "unavailable"] = "unavailable"
    stock_idea_message: Optional[str] = "No verified recent stock research idea is available."
    advisor_assumptions: Optional[AdvisorAssumptions] = None
    plan_source: str = Field(default="rule_based", description="ai | rule_based")


# ============= Account and Saved Data Models =============
# Field names match the database columns.

class SavedDataInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class UsernameRequest(SavedDataInput):
    username: str = Field(pattern=r"^[A-Za-z0-9_]{3,20}$")


class DeleteAccountRequest(SavedDataInput):
    user_id: UUID


class MeResponse(BaseModel):
    user_id: UUID
    username: Optional[str]
    is_admin: bool


class FinancialProfileInput(SavedDataInput):
    """Any answer may be blank. A save replaces the whole profile, so a missing field becomes null."""
    monthly_budget: Optional[float] = Field(default=None, ge=0, le=1e9)
    current_savings: Optional[float] = Field(default=None, ge=0, le=1e12)
    has_emergency_fund: Optional[bool] = None
    risk_level: Optional[RiskTolerance] = None
    goal_code: Optional[FinancialGoal] = None
    time_horizon_years: Optional[int] = Field(default=None, ge=1, le=50)


class FinancialProfile(BaseModel):
    """A null field has not been answered; all are null before the first save."""
    monthly_budget: Optional[float] = None
    current_savings: Optional[float] = None
    has_emergency_fund: Optional[bool] = None
    risk_level: Optional[RiskTolerance] = None
    goal_code: Optional[FinancialGoal] = None
    time_horizon_years: Optional[int] = None
    updated_at: Optional[datetime] = None


class SavedLoanInput(SavedDataInput):
    loan_type: LoanType
    loan_name: str = Field(min_length=1, max_length=120, pattern=r"^[^\x00]+$")
    principal: float = Field(ge=0, le=1e11)
    interest_rate_percent: float = Field(ge=0, le=100, description="Annual rate as a percentage, e.g. 6.5")
    minimum_payment: float = Field(ge=0, le=1e9)
    term_months: Optional[int] = Field(default=None, gt=0, le=1200)
    sort_order: int = Field(default=0, ge=0, le=100000)


class SavedLoan(BaseModel):
    loan_id: UUID
    loan_type: LoanType
    loan_name: str
    principal: float
    interest_rate_percent: float
    minimum_payment: float
    term_months: Optional[int]
    sort_order: int
    created_at: datetime
    updated_at: datetime


class SavedPlanAllocation(BaseModel):
    ticker: str
    name: str
    category: str
    percentage: float
    monthly_amount: float
    reason: Optional[str]
    price_at_recommendation: Optional[float]


class SavedPlan(BaseModel):
    plan_id: UUID
    risk_level: RiskTolerance
    monthly_amount: float
    goal_text: Optional[str]
    status: str
    ai_model: Optional[str]  # null = rule-based
    error_code: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]
    allocations: List[SavedPlanAllocation]


class EventRequest(SavedDataInput):
    # Everything else is recorded by the backend when it happens.
    event_type: Literal["sign_in", "sign_out"]


class FeedbackRequest(SavedDataInput):
    source: str = Field(min_length=1, max_length=120, pattern=r"^[^\x00]+$")
    reaction: Literal["useful", "confusing", "missing-context", "bug"]
