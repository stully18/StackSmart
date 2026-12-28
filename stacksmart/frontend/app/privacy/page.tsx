import type { Metadata } from 'next'
import Link from 'next/link'
import AnalyticsChoice from '@/app/components/AnalyticsChoice'

export const metadata: Metadata = {
  title: 'Privacy Policy — StackSmart',
  description: 'How StackSmart collects, uses, and protects your personal information.',
}

export default function PrivacyPage() {
  return (
    <div className="min-h-screen bg-background text-text-primary">
      <div className="max-w-3xl mx-auto px-6 py-16">
        <Link
          href="/"
          className="text-sm text-text-muted hover:text-text-secondary transition-colors mb-8 inline-block"
        >
          ← Back to home
        </Link>

        <h1 className="font-serif text-4xl tracking-[-0.03em] text-text-primary mb-2">Privacy Policy</h1>
        <p className="text-text-muted text-sm mb-12">Last updated: December 28, 2026</p>

        <div className="prose prose-invert max-w-none space-y-10 text-text-secondary leading-[1.8]">

          <section>
            <h2 className="font-semibold text-xl text-text-primary mb-3">1. What We Collect</h2>
            <ul className="list-disc pl-5 space-y-2">
              <li><strong className="text-text-primary">Account</strong>: your name, email address and username. If you sign up with a password, only a scrambled (hashed) form of it is stored. If you use Google, Google shares your name, email address and profile picture.</li>
              <li><strong className="text-text-primary">Loans</strong>: a loan is saved to your account only when you press Save. When you run the Debt Optimizer, every loan on the page, saved or not, is sent to our server with your monthly spare cash to work out the result. That copy is not kept.</li>
              <li><strong className="text-text-primary">Financial profile</strong>: your monthly spare cash, savings, emergency fund, risk level, goal and time horizon, if you choose to enter them. A monthly spare cash amount you type into the Debt Optimizer is saved to your profile automatically.</li>
              <li><strong className="text-text-primary">Investment plans</strong>: every plan you generate, including the monthly amount, risk level, goal text and suggested funds. If a plan fails, we erase the goal text and keep only the amount, risk level and reason it failed.</li>
              <li><strong className="text-text-primary">Feedback</strong>: the reaction you pick, linked to your account. Written notes are optional and are sent without your name or email.</li>
              <li><strong className="text-text-primary">Usage</strong>: actions such as signing in, saving a loan or generating a plan, with the time. We do not record your numbers with them.</li>
              <li><strong className="text-text-primary">Page visits</strong>: only if you accept analytics, the pages you open, the site you came from, your country and your device type. Nothing is collected if you decline.</li>
              <li><strong className="text-text-primary">Sign-in security</strong>: your IP address and browser type while you are signed in, to protect your account.</li>
            </ul>
            <p className="mt-3">
              We never ask for bank or brokerage logins. Numbers you type into the 401(k) and Roth IRA
              calculators stay in your browser.
            </p>
          </section>

          <section>
            <h2 className="font-semibold text-xl text-text-primary mb-3">2. How We Use Your Information</h2>
            <ul className="list-disc pl-5 space-y-2">
              <li>To run the tools and show your saved loans, profile and plans when you return</li>
              <li>To sign you in and keep your account secure</li>
              <li>To send account emails, such as confirmation and password reset codes</li>
              <li>To see total usage and improve StackSmart. Our admin page shows totals only</li>
            </ul>
            <p className="mt-3">We do not sell your personal information to third parties.</p>
          </section>

          <section>
            <h2 className="font-semibold text-xl text-text-primary mb-3">3. AI Investment Plans</h2>
            <p>
              When you generate a plan, the monthly amount, risk level and goal text you entered may be sent to
              an AI provider through OpenRouter. We do not send your name, email or saved loans. The provider
              may keep what it receives, so please leave personal details out of the goal box.
            </p>
          </section>

          <section>
            <h2 className="font-semibold text-xl text-text-primary mb-3">4. Storage and Security</h2>
            <p>
              Your data is stored in a Neon database, encrypted in transit and at rest. Each request is
              limited to the signed-in user&apos;s own data. Your sign-in session is kept in secure cookies
              that page scripts cannot read.
            </p>
          </section>

          <section>
            <h2 className="font-semibold text-xl text-text-primary mb-3">5. Third-Party Services</h2>
            <p>StackSmart uses the following third-party services:</p>
            <ul className="list-disc pl-5 space-y-2 mt-3">
              <li><strong className="text-text-primary">Neon</strong>: sign-in, account emails and database</li>
              <li><strong className="text-text-primary">Vercel</strong>: website hosting, and page-visit analytics if you accept them</li>
              <li><strong className="text-text-primary">Railway</strong>: hosting for the StackSmart API</li>
              <li><strong className="text-text-primary">Google</strong>: sign-in, only if you choose it</li>
              <li><strong className="text-text-primary">OpenRouter</strong>: AI investment plans, as described above</li>
              <li><strong className="text-text-primary">Formspark</strong>: delivery of written feedback notes</li>
              <li><strong className="text-text-primary">Yahoo Finance and Alpha Vantage</strong>: market data (no personal data shared)</li>
            </ul>
          </section>

          <section>
            <h2 className="font-semibold text-xl text-text-primary mb-3">6. Your Choices</h2>
            <p>
              You can remove a saved loan or plan at any time, and change your name, password and financial
              profile in Settings. You can also delete your account there. That removes your account, profile,
              loans, plans and feedback reactions. Usage records stay, with no link to you, so our totals
              remain correct.
            </p>
            <AnalyticsChoice />
          </section>

          <section>
            <h2 className="font-semibold text-xl text-text-primary mb-3">7. Contact</h2>
            <p>
              If you have questions about this privacy policy or need help deleting your data, please email
              us at{' '}
              <a href="mailto:support@stacksmart.dev" className="text-primary hover:text-primary-hover transition-colors">
                support@stacksmart.dev
              </a>
              .
            </p>
          </section>

        </div>
      </div>
    </div>
  )
}
