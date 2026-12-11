import * as React from "react";

import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-label-sm font-medium tabular-nums transition-colors duration-100 ease-out [&_svg]:pointer-events-none [&_svg]:size-3.5 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary:
          "border-border bg-primary-container text-on-primary-container",
        emerald:
          "border-emerald-border bg-emerald-container text-on-emerald-container",
        amber: "border-amber-border bg-amber-container text-on-amber-container",
        rose: "border-rose-border bg-rose-container text-on-rose-container",
        slate: "border-slate-border bg-slate-container text-on-slate-container",
        subtle: "border-border bg-surface-subtle text-on-surface-subtle",
        outline: "border-border bg-surface text-on-surface",
      },
    },
    defaultVariants: {
      variant: "outline",
    },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {
  asChild?: boolean;
}

function Badge({ className, variant, asChild = false, ...props }: BadgeProps) {
  const Comp = asChild ? Slot : "span";
  return (
    <Comp data-slot="badge" className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}

export { Badge };
