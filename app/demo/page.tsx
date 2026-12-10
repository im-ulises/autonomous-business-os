import { notFound } from "next/navigation";

// Do not import legacy demo code: disabled routes must not bundle seed data.
export default function DemoPage() {
  notFound();
}
