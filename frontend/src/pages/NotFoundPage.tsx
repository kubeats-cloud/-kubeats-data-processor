import { Compass } from "lucide-react";
import { Link } from "react-router-dom";

import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";

export function NotFoundPage() {
  return (
    <>
      <PageHeader title="Page not found" />
      <EmptyState
        icon={Compass}
        title="That page does not exist"
        description="The link may be stale, or the job it pointed at was deleted."
        action={
          <Button asChild variant="accent">
            <Link to="/">Back to dashboard</Link>
          </Button>
        }
      />
    </>
  );
}
