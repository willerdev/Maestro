"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { accountHome } from "@/lib/accounts";
import { useRouteId } from "@/lib/routeId";

export default function RulesPage() {
  const accountId = useRouteId();
  const router = useRouter();
  useEffect(() => {
    router.replace(accountHome("metaapi", String(accountId || "")));
  }, [accountId, router]);
  return null;
}
