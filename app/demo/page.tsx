import { notFound } from "next/navigation";
import { OperatingConsole } from "../components/OperatingConsole";

// Opt-in preview only. This route must stay disabled in live deployments.
export default function DemoPage() {
  if (process.env.NEXT_PUBLIC_AUTONOMOUS_DEMO_ENABLED !== "true") notFound();
  return <OperatingConsole />;
}
