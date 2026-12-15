import { CapsuleDetail } from "@/components/capsule-screens";
export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <CapsuleDetail id={id} />;
}
