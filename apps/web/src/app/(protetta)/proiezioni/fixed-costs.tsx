import Link from "next/link";

import Icon from "@/components/icons";

// The company's fixed costs are no longer entered here (one number a month) but
// in their own section, with categories, recurring and one-off (ADR-0022). What
// is left here is the link to the right year.
export default function FixedCosts({ year }: { year: number }) {
  return (
    <Link href={`/costi-fissi?anno=${year}`} className="secondary-button">
      Costi fissi del {year}
      <Icon name="freccia" size={14} />
    </Link>
  );
}
