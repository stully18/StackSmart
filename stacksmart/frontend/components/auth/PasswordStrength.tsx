type Strength = 'weak' | 'good' | 'strong'

const LOOK: Record<Strength, { text: string; tone: string; bar: string }> = {
  weak: { text: 'Weak', tone: 'text-red-400', bar: 'w-1/3 bg-destructive' },
  good: { text: 'Good', tone: 'text-warning', bar: 'w-2/3 bg-warning' },
  strong: { text: 'Strong', tone: 'text-success', bar: 'w-full bg-success' },
}

export function passwordStrength(password: string): Strength {
  const hasBasics = password.length >= 12 && /[A-Z]/.test(password) && /[a-z]/.test(password) && /[0-9]/.test(password)
  if (!hasBasics) return 'weak'
  return /[!@#$%^&*()_+\-=[\]{};':"\\|,.<>/?]/.test(password) ? 'strong' : 'good'
}

export default function PasswordStrength({ password }: { password: string }) {
  if (!password) return null
  const { text, tone, bar } = LOOK[passwordStrength(password)]
  return (
    <div className="mt-3">
      <div className="mb-2 flex items-center justify-between text-xs">
        <span className="font-medium text-text-secondary">Password strength:</span>
        <span className={`font-semibold ${tone}`}>{text}</span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-elevated">
        <div className={`h-full transition-all duration-300 ${bar}`} />
      </div>
    </div>
  )
}
