export const usd = (amount: number) =>
  amount.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 2 })

export const RISK_LABELS = {
  conservative: 'Low risk',
  moderate: 'Balanced',
  aggressive: 'Higher risk',
} as const

export const GOAL_LABELS = {
  wealth_building: 'Build wealth',
  income_generation: 'Earn income',
  capital_preservation: 'Protect savings',
  debt_freedom: 'Get out of debt',
} as const
