import { BankBrowser, BookmarkButton } from "@/components/questions";
import { PageHeader } from "@/components/ui";
import { Tabs } from "@/components/ui/table";

export default function StudentQuestionBankPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Study" title="Question bank"
                  description="Past questions from your courses: search by keyword, filter by year, exam and topic, reveal the answer when you're ready, and bookmark ones to revise." />
      <Tabs tabs={[{ key: "all", label: "All questions" }, { key: "saved", label: "Bookmarked" }]}>
        {(tab) => tab === "all"
          ? <BankBrowser actions={(q) => <BookmarkButton q={q} />} filterKey="student-bank" />
          : <BankBrowser initial={{ bookmarked: true }} actions={(q) => <BookmarkButton q={q} />} filterKey="student-saved"
                         emptyText="Bookmark questions with the ribbon button to collect them here." />}
      </Tabs>
    </div>
  );
}
