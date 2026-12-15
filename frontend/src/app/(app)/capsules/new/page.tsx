import { Suspense } from "react";
import { EditorRoute } from "@/components/capsule-editor";
import { Loading } from "@/components/shared";
export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <EditorRoute />
    </Suspense>
  );
}
