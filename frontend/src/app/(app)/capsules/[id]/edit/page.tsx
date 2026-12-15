import { Suspense } from "react";
import { EditorRoute } from "@/components/capsule-editor";
import { Loading } from "@/components/shared";
export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <Suspense fallback={<Loading />}>
      <EditorRoute id={id} />
    </Suspense>
  );
}
