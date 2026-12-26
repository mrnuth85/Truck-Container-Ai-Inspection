import type { ReactNode } from 'react';
import { ChevronDown } from 'lucide-react';
import { Button } from './ui/button';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from './ui/collapsible';

export function Disclosure({
  title,
  children,
  className,
  lang,
}: {
  title: ReactNode;
  children: ReactNode;
  className?: string;
  lang?: string;
}) {
  return (
    <Collapsible className={className} lang={lang}>
      <CollapsibleTrigger asChild>
        <Button type="button" variant="ghost" className="disclosure">
          {title}
          <ChevronDown size={15} />
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent forceMount>{children}</CollapsibleContent>
    </Collapsible>
  );
}
