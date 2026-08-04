import { LoginForm } from "./LoginForm";

// force-dynamic because the form's behaviour depends on runtime backend config
// (the active auth provider), which must not be baked in at build time.
export const dynamic = "force-dynamic";

export default function LoginPage() {
  return <LoginForm />;
}
