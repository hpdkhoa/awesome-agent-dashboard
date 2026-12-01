// What the plan waits for, and the box that has not answered: never an empty plan in its place.
export function PlanReading({ what, stuck }: { what: string[]; stuck: string[] }) {
  return (
    <p className="muted" data-plan-reading={what.join(",")}>
      Loading {what.join(", ")}{stuck.length > 0 && <span className="wait-fg"> · {stuck.join(", ")} has not answered: asked again every 5 s</span>}
    </p>
  );
}
