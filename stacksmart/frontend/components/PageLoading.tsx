/** Shown while a protected page waits to learn who is signed in. */
export default function PageLoading() {
  return (
    <main className="min-h-screen bg-background flex items-center justify-center">
      <div role="status" className="text-center">
        <div aria-hidden className="inline-block animate-spin rounded-full h-12 w-12 border-b-2 border-primary" />
        <p className="text-text-secondary mt-4">Loading...</p>
      </div>
    </main>
  )
}
