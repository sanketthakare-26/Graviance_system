import { CaseDetail } from "@/components/officer/CaseDetail";

export default async function GrievancePage({ params }: PageProps<"/officer/grievances/[id]">) {
  const { id } = await params;
  return <CaseDetail id={id} />;
}
