import { Suspense } from "react";
import { DocumentView } from "@/components/views/DocumentView";
import { Skeleton } from "@/components/ui";

export default function DocumentPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-6xl space-y-4">
          <Skeleton className="h-24" />
          <Skeleton className="h-96" />
        </div>
      }
    >
      <DocumentView />
    </Suspense>
  );
}
