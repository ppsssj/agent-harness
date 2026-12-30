import { Card } from "./Card";

const extra = { tone: "loud" };

export function Header() {
  return (
    <div>
      <Card title="Header" tone="calm" />
      <Card title="Header 2" tone="calm" />
    </div>
  );
}

export function Footer() {
  return <Card title="Footer" {...extra} />;
}

export function Plain() {
  return <Card />;
}
