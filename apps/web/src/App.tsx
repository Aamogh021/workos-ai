import { Button } from "@/components/ui/button";

export default function App() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 p-8 text-center">
      <p className="text-sm font-medium tracking-wide text-muted-foreground uppercase">
        Phase 0 scaffolding
      </p>
      <h1 className="text-4xl font-semibold tracking-tight">WorkOS AI</h1>
      <p className="max-w-md text-muted-foreground">
        Placeholder dashboard. Product functionality is not implemented in
        Phase 0.
      </p>
      <Button variant="outline" disabled>
        Placeholder
      </Button>
    </main>
  );
}
