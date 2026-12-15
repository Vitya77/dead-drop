import { Suspense } from "react";
import { AuthScreen } from "@/components/auth-screen";
import { Loading } from "@/components/shared";
export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <AuthScreen mode="forgot-password" />
    </Suspense>
  );
}
