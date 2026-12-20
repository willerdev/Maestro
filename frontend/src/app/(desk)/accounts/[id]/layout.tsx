export function generateStaticParams() {
  return [{ id: "_" }];
}

export default function AccountIdLayout({ children }: { children: React.ReactNode }) {
  return children;
}
