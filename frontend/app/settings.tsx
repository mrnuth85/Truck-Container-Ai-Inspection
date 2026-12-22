import { Collapsible, CollapsibleTrigger, CollapsibleContent } from '../components/ui/collapsible';
import { SlidersHorizontal, ChevronDown } from 'lucide-react';
import { Checkbox } from '../components/ui/checkbox';
import { Card } from '../components/ui/card';
import { Label } from '../components/ui/label';
import { NativeSelect, NativeSelectOption } from '../components/ui/native-select';
import { Input } from '../components/ui/input';
import { Button } from '../components/ui/button';
import { useEffect, useState } from 'react';
import { api, fields, Row, Run } from './api';
export default function Settings({ run }: { run: Run }) {
  const [policy, setPolicy] = useState<Row>();
  const [message, setMessage] = useState('');
  useEffect(() => {
    run(async () => setPolicy(await api('settings')));
  }, []);
  if (!policy) return null;
  return (
    <Card asChild>
      <Collapsible className="panel policy">
        <CollapsibleTrigger asChild>
          <Button variant="ghost" className="policyTrigger">
            <SlidersHorizontal size={18} /> Routing and analysis settings <ChevronDown size={17} />
          </Button>
        </CollapsibleTrigger>
        <CollapsibleContent forceMount>
          <form
            className="grid"
            onChange={() => setMessage('')}
            onSubmit={(e) => {
              e.preventDefault();
              const values = fields(e.currentTarget);
              run(async () => {
                const result = await api(
                  'settings',
                  {
                    ...values,
                    fallback: !!values.fallback,
                  },
                  'PUT',
                );
                setPolicy(result);
                setMessage('Saved for new jobs');
              });
            }}
          >
            <Label>
              Route by
              <NativeSelect name="strategy" defaultValue={policy.strategy}>
                <NativeSelectOption value="priority">Priority</NativeSelectOption>
                <NativeSelectOption value="fastest">Measured speed</NativeSelectOption>
                <NativeSelectOption value="cost">Estimated cost</NativeSelectOption>
                <NativeSelectOption value="quality">Configured quality</NativeSelectOption>
              </NativeSelect>
            </Label>
            <Label>
              Default mode
              <NativeSelect name="default_mode" defaultValue={policy.default_mode}>
                {['FAST', 'STANDARD', 'ADVANCED'].map((m) => (
                  <NativeSelectOption key={m}>{m}</NativeSelectOption>
                ))}
              </NativeSelect>
            </Label>
            {Object.entries({
              concurrency: 'Parallel images (1–8)',
              timeout: 'Timeout (5–120 seconds)',
              retries: 'Retries (0–3)',
              share_minutes: 'Link lifetime (1–1440 minutes)',
            }).map(([key, name]) => (
              <Label key={key}>
                {name}
                <Input name={key} type="number" defaultValue={policy[key]} required />
              </Label>
            ))}
            <Label className="wide row">
              <Checkbox name="fallback" defaultChecked={policy.fallback} />
              Authorize sending photos to additional enabled providers if the first fails
            </Label>
            <div className="row wide">
              <Button variant="default" className="primary">
                Save settings
              </Button>
              {message}
            </div>
          </form>
        </CollapsibleContent>
      </Collapsible>
    </Card>
  );
}
