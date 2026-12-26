import { useState } from 'react';
import { Check, ListFilter, LoaderCircle, ScanEye } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Checkbox } from '../components/ui/checkbox';
import { api } from './api';

export default function ModelPicker({ id, model, choose }: {
  id?: number;
  model: string;
  choose: (id: string) => void;
}) {
  const [models, setModels] = useState<string[] | null>(null);
  const [vision, setVision] = useState(new Set<string>());
  const [visionOnly, setVisionOnly] = useState(false);
  const [testing, setTesting] = useState(false);
  const [test, setTest] = useState<{ model: string; message: string; failed: boolean } | null>(null);
  const [query, setQuery] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function load(form: HTMLFormElement) {
    const values = new FormData(form);
    const endpoint = String(values.get('endpoint') || '').trim();
    if (!endpoint) {
      setError('Enter the full vision endpoint first.');
      return;
    }
    setError('');
    setBusy(true);
    setQuery('');
    setModels(null);
    try {
      const result = await api('providers/models' + (id ? '?id=' + id : ''), {
        endpoint, adapter: values.get('adapter'), key: values.get('key'),
      });
      setVision(new Set<string>(result.vision));
      setModels(result.models);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load models.');
    } finally {
      setBusy(false);
    }
  }

  async function testSelected(form: HTMLFormElement) {
    const values = new FormData(form);
    const endpoint = String(values.get('endpoint') || '').trim();
    const mode = values.get('modes');
    setTest(null);
    setTesting(true);
    try {
      if (!endpoint) throw Error('Enter the full vision endpoint first.');
      if (!mode) throw Error('Select a mode first.');
      const result = await api('providers/test-model' + (id ? '?id=' + id : ''), {
        endpoint, adapter: values.get('adapter'), key: values.get('key'), model, mode,
        mapping: JSON.parse(String(values.get('mapping') || '{}')),
      });
      setTest({ model, failed: false, message: `Vision test passed · ${mode} · ${result.duration_ms} ms` });
    } catch (e) {
      setTest({ model, failed: true, message: e instanceof SyntaxError ? 'Check the custom mapping JSON.' :
        e instanceof Error ? e.message : 'Vision test failed.' });
    } finally {
      setTesting(false);
    }
  }

  const matches = models?.filter((name) => (!visionOnly || vision.has(name)) && name.toLowerCase().includes(query.toLowerCase().trim())) || [];
  return (
    <div className="wide modelPicker">
      <div className="modelField">
        <label>Model ID
          <Input name="model" value={model} onChange={(e) => choose(e.target.value)}
            maxLength={150} required placeholder="Enter a model ID or load models" />
        </label>
        <Button type="button" disabled={busy} onClick={(e) => load(e.currentTarget.form!)}>
          {busy ? <LoaderCircle className="animate-spin" size={16} /> : <ListFilter size={16} />}
          {busy ? 'Loading…' : models ? 'Reload models' : 'Load models'}
        </Button>
        <Button type="button" disabled={testing || !model.trim()}
          onClick={(e) => testSelected(e.currentTarget.form!)}>
          {testing ? <LoaderCircle className="animate-spin" size={16} /> : <ScanEye size={16} />}
          {testing ? 'Testing…' : 'Test selected model'}
        </Button>
      </div>
      <small>Tests use the first checked mode and one blank image. Provider charges may apply.</small>
      {test && test.model === model && <small className="modelTest" role={test.failed ? 'alert' : 'status'}>
        {test.model} · {test.message}
      </small>}
      {error && <small role="alert">{error}</small>}
      {models && <div className="modelCatalog">
        <div className="spread">
          <strong role="status">{matches.length} of {models.length} models</strong>
          <label className="row">
            <Checkbox checked={visionOnly} onCheckedChange={(checked) => setVisionOnly(checked === true)} />
            Vision only ({vision.size})
          </label>
          <Button type="button" onClick={() => setModels(null)}>Close list</Button>
        </div>
        <Input type="search" aria-label="Search model IDs" placeholder="Search model IDs…" value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              if (matches.length === 1) choose(matches[0]);
            }
          }} />
        <div className="modelChoices">
          {matches.map((name) => <button type="button" key={name} aria-pressed={name === model}
            onClick={() => choose(name)}>
            <span>{name}</span>
            <span className="modelFlags">{vision.has(name) && <small>Vision</small>}{name === model && <Check size={16} />}</span>
          </button>)}
        </div>
        <small>{matches.length ? 'Choose a vision-capable model, then Save to apply.' :
          visionOnly && !vision.size ? 'No confirmed vision metadata. Turn off Vision only to browse all IDs.' :
          models.length ? 'No matching IDs. Try a different search.' : 'No models returned. Enter an ID manually.'}</small>
      </div>}
    </div>
  );
}
