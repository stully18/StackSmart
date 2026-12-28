export interface LoanData {
  loan_name: string;
  principal: number;
  interest_rate: number;
  minimum_payment: number;
}

export interface MarketAssumptions {
  expected_annual_return: number;
  volatility: number;
  risk_free_rate: number;
}

export interface MonthlyBreakdown {
  month: number;
  debt_path_net_worth: number;
  invest_path_net_worth: number;
  debt_path_loan_balance: number;
  invest_path_loan_balance: number;
  invest_path_portfolio_value: number;
}

export interface InvestmentAllocation {
  name: string;
  ticker: string;
  percentage: number;
  monthly_amount: number;
  description: string;
  risk_level: string;
}

export interface OptimizationResult {
  recommendation: string;
  net_worth_debt_path: number;
  net_worth_invest_path: number;
  monthly_breakdown: MonthlyBreakdown[];
  crossover_month: number | null;
  confidence_score: number;
  investment_allocations?: InvestmentAllocation[];
  investment_strategy?: string;
}

export interface OptimizationRequest {
  loan: LoanData;
  monthly_budget: number;
  months_until_graduation: number;
  market_assumptions: MarketAssumptions;
}

// ============= Multi-Loan Types =============

export type LoanType = 'student_loan' | 'car_loan' | 'credit_card' | 'personal_loan' | 'other';

export interface Loan {
  id: string;
  loan_type: LoanType;
  loan_name: string;
  principal: number;
  interest_rate: number;
  minimum_payment: number;
  term_months?: number;
}

export interface MultiLoanRequest {
  loans: Omit<Loan, 'id'>[];  // Backend doesn't need id
  monthly_budget: number;
  months_until_graduation: number;
  market_assumptions: MarketAssumptions;
}

// ============= Saved data (FastAPI; names match the database columns) =============

// A saved loan. `interest_rate_percent` is the percentage the user typed
// (e.g. 7.5), NOT a decimal.
export interface LoanRecord {
  loan_id: string;
  loan_type: LoanType;
  loan_name: string;
  principal: number;
  interest_rate_percent: number;
  minimum_payment: number;
  term_months: number | null;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export type LoanPayload = Omit<LoanRecord, 'loan_id' | 'created_at' | 'updated_at'>;

export interface AccountInfo {
  user_id: string;
  username: string | null; // null until the user chooses one
  is_admin: boolean;
}

export type RiskLevel = 'conservative' | 'moderate' | 'aggressive';
export type GoalCode = 'wealth_building' | 'income_generation' | 'capital_preservation' | 'debt_freedom';

// Null means unanswered.
export interface FinancialProfile {
  monthly_budget: number | null;
  current_savings: number | null;
  has_emergency_fund: boolean | null;
  risk_level: RiskLevel | null;
  goal_code: GoalCode | null;
  time_horizon_years: number | null;
  updated_at?: string | null;
}

export interface SavedPlanAllocation {
  ticker: string;
  name: string;
  category: string;
  percentage: number;
  monthly_amount: number;
  reason: string | null;
  price_at_recommendation: number | null;
}

export interface SavedPlan {
  plan_id: string;
  risk_level: RiskLevel;
  monthly_amount: number;
  goal_text: string | null;
  status: string;
  ai_model: string | null; // null = rule-based
  error_code: string | null;
  created_at: string;
  completed_at: string | null;
  allocations: SavedPlanAllocation[]; // a low-risk plan has one row, ticker "HYSA" (savings)
}

// Events the browser reports. The backend records the rest when they happen.
export type AppEventType = 'sign_in' | 'sign_out';

export type FeedbackReaction = 'useful' | 'confusing' | 'missing-context' | 'bug';

// Site-wide totals. Never describes an individual user.
export interface AdminStats {
  total_users: number;
  signups_by_day: { date: string; count: number }[];
  active_users_7d: number;
  active_users_30d: number;
  returning_users: number;
  loans_saved: number;
  plans_generated: number;
  top_funds: { ticker: string; name: string; plan_count: number }[];
  feedback_by_reaction: { reaction: string; count: number }[];
  events_by_type: { event_type: string; count: number }[];
}

export interface DebtPriority {
  loan_name: string;
  loan_type: string;
  priority: number;
  interest_rate: number;
  recommended_extra_payment: number;
  reason: string;
  guaranteed_return: number;
}

export interface PersonalizedPlanGenerationStatus {
  unlimited: true;
  limit: null;
  used_count?: number;
  remaining: null;
  used_today: false;
  generation: null | {
    id: string;
    generated_on: string;
    status: 'pending' | 'completed' | 'failed';
    provider: string;
    model: string;
    created_at: string;
    completed_at: string | null;
  };
}

export interface MultiLoanResult {
  overall_recommendation: 'pay_debts' | 'invest';
  debt_priorities: DebtPriority[];
  investment_recommendation?: InvestmentAllocation[];
  net_worth_projection: {
    current: number;
    debt_path_1yr: number;
    debt_path_5yr: number;
    invest_path_1yr: number;
    invest_path_5yr: number;
    final_debt_path: number;
    final_invest_path: number;
  };
  reasoning: string[];
  confidence_score: number;
}

// ============= AI Advisor Dashboard Types =============
// Mirror the richer advisor-dashboard payload that the backend can return
// (OpenRouter-backed or rule-based fallback). The page renders these sections
// above the existing ETF allocation / projection sections.

export type AdvisorCardCategory =
  | 'investing'
  | 'etf_allocation'
  | 'satellite_stock'
  | 'debt'
  | 'emergency_fund'
  | 'cashflow'
  | 'goal'
  | 'assumptions'
  | string;

export type AdvisorConfidence = 'high' | 'medium' | 'low' | string;

export type PlanSource = 'ai' | 'rule_based' | string;

export interface AdvisorCard {
  title: string;
  priority: number; // 1..8
  category: AdvisorCardCategory;
  recommendation: string;
  rationale: string;
  action_items: string[];
  monthly_amount?: number | null;
  confidence?: AdvisorConfidence | null;
}

export interface MonthlyActionPlan {
  available_monthly_amount?: number | null;
  etf_investing_amount?: number | null;
  debt_extra_payment_amount?: number | null;
  emergency_fund_amount?: number | null;
  liquidity_savings_amount?: number | null;
  notes: string[];
}

export interface SatelliteStockIdea {
  ticker: string;
  name: string;
  allocation_percent: number; // Research only: 0
  monthly_amount: number;
  reason: string;
  risk_note: string;
  sector: string;
  as_of: string;
  supporting_context: string;
}

export interface AdvisorAssumptions {
  confidence: AdvisorConfidence;
  data_used: string[];
  missing_data: string[];
  caveats: string[];
}
