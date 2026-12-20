export function generateStaticParams() {
  return [{ id: "_" }];
}

export default function PassPropIdLayout({ children }: { children: React.ReactNode }) {
  return children;
}
