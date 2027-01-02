import React, {useState} from 'react';
import rankings from '@site/src/data/model-rankings.json';
import styles from './ModelTrainingCharts.module.css';

/**
 * Figures for the "how we trained our own models" post.
 * Grey is the other model or the LLM alone, the accent is ours. The ranking examples and the Priya figure are
 * recorded model output about invented people.
 */

type Bar = {label: string; value: number; text: string; ours?: boolean};

function Figure({title, sub, note, children}: {title: string; sub?: string; note?: React.ReactNode; children: React.ReactNode}) {
  return (
    <figure className={styles.chart}>
      <figcaption className={styles.title}>{title}</figcaption>
      {sub && <div className={styles.sub}>{sub}</div>}
      {children}
      {note && <div className={styles.note}>{note}</div>}
    </figure>
  );
}

function Bars({rows, max}: {rows: Bar[]; max: number}) {
  return (
    <div className={styles.rows}>
      {rows.map((r) => (
        <div key={r.label} className={styles.row} title={`${r.label}: ${r.text}`}>
          <span className={r.ours ? styles.labelOurs : styles.label}>{r.label}</span>
          <div className={styles.barLine}>
            <span className={r.ours ? styles.barOurs : styles.barOld} style={{width: `${(r.value / max) * 100}%`}} />
            <span className={r.ours ? styles.valueOurs : styles.value}>{r.text}</span>
          </div>
        </div>
      ))}
    </div>
  );
}

function PairedBars({rows, max, names, fmt}: {rows: {label: string; old: number; ours: number}[]; max: number; names: [string, string]; fmt: (v: number) => string}) {
  return (
    <>
      <div className={styles.legend}>
        <span><i className={styles.swatchOld} /> {names[0]}</span>
        <span><i className={styles.swatchOurs} /> {names[1]}</span>
      </div>
      <div className={styles.rows}>
        {rows.map((r) => (
          <div key={r.label} className={styles.row} title={`${r.label}: ${names[0]} ${fmt(r.old)}, ${names[1]} ${fmt(r.ours)}`}>
            <span className={styles.label}>{r.label}</span>
            <div className={styles.pair}>
              <div className={styles.barLine}>
                <span className={styles.barOld} style={{width: `${(r.old / max) * 100}%`}} />
                <span className={styles.value}>{fmt(r.old)}</span>
              </div>
              <div className={styles.barLine}>
                <span className={styles.barOurs} style={{width: `${(r.ours / max) * 100}%`}} />
                <span className={styles.valueOurs}>{fmt(r.ours)}</span>
              </div>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}

function Toggle({on, onClick, children}: {on: boolean; onClick: () => void; children: React.ReactNode}) {
  return (
    <button type="button" aria-pressed={on} className={on ? styles.choiceOn : styles.choice} onClick={onClick}>
      {children}
    </button>
  );
}

/** Where each model sits and what it is asked. */
export function HarnessMap() {
  const steps = [
    {when: 'Finding', asks: 'Which memories are anywhere near this question?', tuned: 'Retrieval and speed', ours: 'hs-embed-1', size: '112M'},
    {when: 'Ranking', asks: 'Which of those actually helps?', tuned: 'Ranking memories', ours: 'hs-rerank-1', size: '114M'},
    {when: 'Deciding', asks: 'Is this new? Does it change anything? Is this enough to answer?', tuned: 'Small decisions an LLM used to make', ours: 'hs-decide-1-flash', size: '0.8B'},
  ];
  return (
    <Figure title="Three questions Hindsight keeps asking, and who answers them">
      <div className={styles.map}>
        <span className={styles.columnHead}>Step</span>
        <span className={styles.columnHead}>The question</span>
        <span className={styles.columnHead}>What we tune for</span>
        <span className={styles.columnHead}>The model</span>
        {steps.map((s) => (
          <React.Fragment key={s.ours}>
            <span className={styles.mapWhen}>{s.when}</span>
            <b>{s.asks}</b>
            <span>{s.tuned}</span>
            <span className={styles.mapOurs}>
              <code>{s.ours}</code>
              <small>{s.size} parameters</small>
            </span>
          </React.Fragment>
        ))}
      </div>
    </Figure>
  );
}

type Example = {question: string; original?: string; asked: string; bank: number; lists: RankedList[]};
type RankedList = {model: string; place: number; memories: RankedMemory[]};
type RankedMemory = {place: number; date: string; text: string; original?: string; right: boolean};

const day = (iso: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC'});

/** One question, two models, and the memories each one brings back. */
function Ranking({title, example, note}: {title: string; example: Example; note: string}) {
  return (
    <Figure title={title} note={note}>
      <div className={styles.question}>
        {example.question}
        {example.original && <small>{example.original}</small>}
        <em>Asked {day(example.asked)}</em>
      </div>
      <div className={styles.twoUp}>
        {example.lists.map(({model, place, memories}, side) => (
          <div key={model} className={styles.ranked}>
            <div className={styles.rankedHead}>
              <code>{model}</code>
              <span className={side ? styles.placeOurs : styles.placeOther}>#{place}</span>
            </div>
            <div role="list" className={styles.rankedList}>
              {memories.map((m, i) => {
                const skipped = i ? m.place - memories[i - 1].place - 1 : 0;
                return (
                  <React.Fragment key={m.place}>
                    {skipped > 0 && <div className={styles.fullLine}>{skipped} more memories</div>}
                    <div role="listitem" className={m.right ? styles.memoryRight : styles.memory}>
                      <span className={styles.position}>{m.place}</span>
                      <span>
                        {m.text}
                        {m.original && <small>{m.original}</small>}
                        <em>{day(m.date)}{m.right && <b> · the answer</b>}</em>
                      </span>
                    </div>
                  </React.Fragment>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </Figure>
  );
}

export function EmbedderRanking() {
  return <Ranking title="Finding one memory out of 852" example={rankings.embedder} note={`Both embedders searched the same bank of ${rankings.embedder.bank} memories about made-up people. The models read the Japanese; the English is for you.`} />;
}

export function MemoryReranking() {
  return <Ranking title="Ranking a warning from a year ago" example={rankings.reranker} note="Both rerankers sorted the same 100 memories, pulled from a bank of made-up people and projects." />;
}

export function DecisionRanking() {
  return <Ranking title="Ranking when the plans keep changing" example={rankings.decision} note="Both models sorted the same 100 memories, pulled from a bank of made-up people and projects." />;
}

const WHOLE_TEXT_EVERY = 3;

function Cut({name, from, total, kept, deep}: {name: string; from: string; total: number; kept: number[]; deep: number}) {
  return (
    <div className={styles.layers}>
      <div className={styles.layersHead}>
        <code>{name}</code>
        <span>{kept.length} of {total} layers kept from {from}</span>
      </div>
      <div className={styles.layerRow} aria-hidden="true">
        {Array.from({length: total}, (_, i) => (
          <span key={i} className={kept.includes(i) ? styles.layerKept : styles.layerCut}>{i}</span>
        ))}
      </div>
      <div className={styles.slotsHead}>Their new positions</div>
      <div className={styles.slotRow}>
        {kept.map((layer, slot) => {
          const whole = slot % WHOLE_TEXT_EVERY === 0;
          return (
            <div key={layer} className={styles.slot}>
              <span className={`${whole ? styles.slotWhole : styles.slotLocal} ${layer === deep ? styles.slotDeep : ''}`} title={`Layer ${layer} in slot ${slot}: ${whole ? 'reads the whole text' : 'reads a local window'}`}>
                {layer}
              </span>
              <small>slot {slot}</small>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** Which layers stay, and which of them still read the whole text once they are renumbered. */
export function LayerCuts() {
  return (
    <Figure title="Which layers we kept, and where they land" note="Bekko's layer 12 is mmBERT-small's layer 18, so both models keep the same deep layer.">
      <div className={styles.legend}>
        <span><i className={styles.keyWhole} /> Reads the whole text</span>
        <span><i className={styles.keyLocal} /> Reads a local window</span>
        <span><i className={styles.keyKept} /> Kept</span>
        <span><i className={styles.keyCut} /> Removed</span>
      </div>
      <Cut name="hs-embed-1" from="Bekko" total={13} kept={[0, 1, 2, 3, 4, 5, 12]} deep={12} />
      <Cut name="hs-rerank-1" from="mmBERT-small" total={22} kept={[0, 1, 2, 3, 4, 5, 18, 19]} deep={18} />
      <div className={styles.verdictGood}>Every layer still reads the text the way it was trained to</div>
    </Figure>
  );
}

const ANATOMY = [
  {name: 'hs-embed-1', input: 'One piece of text', layers: 7, running: 13, end: 'Average the word pieces', out: '384 numbers'},
  {name: 'hs-rerank-1', input: 'A question and a memory, together', layers: 8, running: 15, end: 'Score the first position', out: 'One relevance score'},
];
const VOCAB = 98;

/** Both small models top to bottom: a big lookup table, then a short stack of layers. */
export function ModelAnatomy() {
  return (
    <Figure title="What's inside the two small models" note="Each word piece looks up one row of the table. Every layer then processes every word piece. Parameter counts are rounded.">
      <div className={styles.anatomy}>
        {ANATOMY.map((m) => (
          <div key={m.name} className={styles.anatomyModel}>
            <code>{m.name}</code>
            <div className={styles.block}>{m.input}</div>
            <div className={styles.blockTable}>
              <b>Vocabulary table</b>
              <span>256,000 rows × 384 numbers</span>
            </div>
            <div className={styles.blockLayers}>
              {Array.from({length: m.layers}, (_, i) => <i key={i} />)}
              <span>{m.layers} transformer layers</span>
            </div>
            <div className={styles.block}>{m.end}</div>
            <div className={styles.blockOut}>{m.out}</div>
            <div className={styles.split} role="img" aria-label={`About ${VOCAB} million parameters in the table and ${m.running} million in the layers`}>
              <span style={{flexGrow: VOCAB}} />
              <b style={{flexGrow: m.running}} />
            </div>
            <div className={styles.splitText}>
              <span>{VOCAB}M looked up</span>
              <b>{m.running}M running</b>
            </div>
          </div>
        ))}
      </div>
    </Figure>
  );
}

export function QueryLatencyChart() {
  return (
    <Figure title="Time to embed one question" sub="Median latency on two virtual CPUs, lower is better" note="AMD EPYC 7763, PyTorch float32. Selected models from the hs-embed-1 model card.">
      <Bars
        max={75.4}
        rows={[
          {label: 'hs-embed-1', value: 16.5, text: '16.5 ms', ours: true},
          {label: 'bge-small-en-v1.5', value: 26.0, text: '26.0 ms'},
          {label: 'multilingual-e5-small', value: 26.3, text: '26.3 ms'},
          {label: 'granite-embedding-97m-r2', value: 75.4, text: '75.4 ms'},
        ]}
      />
    </Figure>
  );
}

export function MemorySearchChart() {
  return (
    <Figure title="Finding the right memory" sub="Higher is better" note="BEAM: share of the evidence found in the top 10. LMEB and MIRACL: nDCG@10. LongEmbed: nDCG@1. All shown out of 100, from the hs-embed-1 model card.">
      <PairedBars
        max={90}
        names={['bge-small-en-v1.5', 'hs-embed-1']}
        fmt={(v) => v.toFixed(1)}
        rows={[
          {label: 'Long chat history, in Hindsight-sized pieces (BEAM 100K)', old: 44.1, ours: 46.5},
          {label: 'A million tokens of history (BEAM 1M)', old: 35.9, ours: 37.5},
          {label: '17 memory datasets (LMEB)', old: 49.5, ours: 52.3},
          {label: 'One detail in a long text (LongEmbed)', old: 23.9, ours: 75.1},
          {label: '7 other languages (MIRACL)', old: 19.6, ours: 52.0},
        ]}
      />
    </Figure>
  );
}

export function RerankerChart() {
  return (
    <Figure title="hs-rerank-1 against the reranker it replaced" sub="nDCG@10, higher is better" note="From the hs-rerank-1 model card. MiniLM only reads English, which is most of the MIRACL gap.">
      <PairedBars
        max={0.9}
        names={['ms-marco-MiniLM-L6-v2', 'hs-rerank-1']}
        fmt={(v) => v.toFixed(3)}
        rows={[
          {label: 'Memory scenes (MemBench)', old: 0.746, ours: 0.771},
          {label: 'Memory in chats (ConvoMem)', old: 0.619, ours: 0.667},
          {label: 'English web (NanoBEIR)', old: 0.654, ours: 0.713},
          {label: '6 languages (MIRACL)', old: 0.209, ours: 0.577},
        ]}
      />
    </Figure>
  );
}

/** Why Hindsight has both. */
export function RerankerOrDecision() {
  const rows = [
    ['Size', '114M', '0.8B, 7 times bigger'],
    ['In Recall', 'The default, on your CPU', 'Takes over ranking when you turn it on'],
    ['Reads', 'One question and one memory at a time', 'Many memories in one request'],
    ['Gives back', 'A relevance score', 'A probability for every answer to every question'],
    ['Also does', '', 'Sorts new facts, checks if there’s enough evidence, screens page updates'],
  ];
  return (
    <Figure title="Two models that can rank memories" note="Long lists can take several requests.">
      <div className={styles.versus}>
        <span />
        <code>hs-rerank-1</code>
        <code>hs-decide-1-flash</code>
        {rows.map(([label, a, b]) => (
          <React.Fragment key={label}>
            <span className={styles.versusLabel}>{label}</span>
            <span>{a || '–'}</span>
            <span>{b}</span>
          </React.Fragment>
        ))}
      </div>
    </Figure>
  );
}

const FACTS = [
  {id: 'thanks', fact: 'Priya said thanks and is heading out to lunch.', relation: 'Small talk', sure: 0.993, match: 'None needed', reword: 'No', write: false},
  {id: 'moved', fact: 'Priya moved to Porto last weekend.', relation: 'Changes something we know', sure: 0.989, match: '“Lives in Lisbon with her sister”', reword: 'Yes', write: true},
];
const JOBS = [
  {when: 'New facts come in', asks: 'Is this new, a repeat, a change or small talk?', skips: 'A writing call'},
  {when: 'Answering a question', asks: 'Does the evidence answer it fully, partly or not at all?', skips: 'Another round of searching'},
  {when: 'Refreshing a page', asks: 'Could this fact change the page?', skips: 'Reading and rewriting for nothing'},
];

/** Two confident answers that go different ways, then the decision model's three jobs outside ranking. */
export function DecisionWork() {
  const [moved, setMoved] = useState(true);
  return (
    <Figure title="Two very sure answers, two different outcomes" sub="Already stored: “Priya lives in Lisbon with her sister.”" note="Recorded answers about a made-up person, as one batch with Hindsight's default instructions. The count covers this writing step.">
      <div className={styles.twoUp}>
        {FACTS.map((f) => {
          const off = f.id === 'moved' && !moved;
          return (
            <div key={f.id} className={off ? styles.decisionOff : styles.decision}>
              <div className={styles.question}>{f.fact}</div>
              <dl>
                <dt>What is it?</dt>
                <dd>
                  <b>{f.relation}</b>, {Math.round(f.sure * 100)}%
                  <span className={styles.barTrack}><span className={styles.barOurs} style={{width: `${f.sure * 100}%`}} /></span>
                </dd>
                <dt>Which memory?</dt>
                <dd>{f.match}</dd>
                <dt>Anything to reword?</dt>
                <dd>{f.reword}</dd>
              </dl>
              <div className={f.write ? styles.toLlm : styles.verdictGood}>{f.write ? 'Send it to the LLM to rewrite' : 'Done. Skip the LLM.'}</div>
            </div>
          );
        })}
      </div>
      <div className={styles.controls}>
        <Toggle on={moved} onClick={() => setMoved(!moved)}>Include the move</Toggle>
        <span className={styles.small} aria-live="polite"><b>{moved ? 'One writing call' : 'No writing call'}</b> for the batch</span>
      </div>
      <div className={styles.jobs}>
        <span className={styles.columnHead}>When</span>
        <span className={styles.columnHead}>What we ask the decision model</span>
        <span className={styles.columnHead}>What the LLM can skip</span>
        {JOBS.map((j) => (
          <React.Fragment key={j.when}>
            <span>{j.when}</span>
            <b>{j.asks}</b>
            <span>{j.skips}</span>
          </React.Fragment>
        ))}
      </div>
    </Figure>
  );
}

type Step = {name: string; what: string; detail?: string[]};

const PIPELINES: {model: string; base: Step[]; tuned: Step[]}[] = [
  {
    model: 'hs-embed-1',
    base: [
      {name: 'Prune', what: 'Bekko, 13 to 7 layers'},
      {name: 'Heal', what: 'Distill from Bekko and Qwen3-Embedding-0.6B', detail: ['12,000 steps', 'learning rate 1e-4']},
    ],
    tuned: [
      {name: 'Fine-tune', what: 'Learn to rank from Qwen3-Reranker-8B', detail: ['2,479 steps', 'learning rate 2e-5']},
      {name: 'Merge', what: 'Half base, half fine-tune'},
    ],
  },
  {
    model: 'hs-rerank-1',
    base: [
      {name: 'Prune', what: 'mmBERT-small, 22 to 8 layers'},
      {name: 'Heal', what: 'Distill from Qwen3-Reranker-8B', detail: ['248M pairs', '242,047 steps', 'learning rate 2e-4']},
    ],
    tuned: [
      {name: 'Fine-tune', what: 'Learn memory, with bge-reranker-v2-m3 as the teacher', detail: ['270,000 memory pairs', '1,980 steps', 'learning rate 5e-5']},
    ],
  },
  {
    model: 'hs-decide-1-flash',
    base: [
      {name: 'Start', what: 'Qwen3.5-0.8B'},
      {name: 'Train', what: "Hindsight's own requests, in two runs we merged", detail: ['2,839 and 1,603 steps', 'learning rate 5e-6']},
    ],
    tuned: [
      {name: 'Fine-tune', what: 'Ranking long lists of text and page images', detail: ['1,783 steps', 'learning rate 5e-6']},
      {name: 'Merge', what: '75% fine-tune, 25% base'},
    ],
  },
];

function Steps({title, steps, ours}: {title: string; steps: Step[]; ours?: boolean}) {
  return (
    <div className={ours ? styles.phaseOurs : styles.phase}>
      <div className={styles.phaseTitle}>{title}</div>
      {steps.map((s) => (
        <div key={s.name} className={styles.step}>
          <b>{s.name}</b>
          <span>
            {s.what}
            {s.detail && <small>{s.detail.join(' · ')}</small>}
          </span>
        </div>
      ))}
    </div>
  );
}

/** How each released model was made: a base model first, then a fine-tune of it. */
export function TrainingPipeline() {
  return (
    <Figure title="From base model to release">
      {PIPELINES.map((p) => (
        <div key={p.model} className={styles.pipeline}>
          <code>{p.model}</code>
          <div className={styles.phases}>
            <Steps title="Base model" steps={p.base} />
            <span className={styles.phaseArrow} aria-hidden="true">→</span>
            <Steps title="Release" steps={p.tuned} ours />
          </div>
        </div>
      ))}
    </Figure>
  );
}

const BOARD = 'https://benchmarks.hindsight.ai/leaderboards';

/** One LLM refreshing knowledge pages, alone and with the decision model. */
export function PageRefreshChart() {
  const rows = [
    ['LLM calls', '12.9', '3.7'],
    ['Decision calls', '0', '82.2'],
    ['Cost per 1,000 refreshes', '$344', '$94'],
    ['Attempts passed', '30 of 40', '33 of 40'],
  ];
  return (
    <Figure title="What Gemini 4 Hydrogen has to read to refresh a page" sub="LLM input tokens per refresh" note={<>Averages per refresh over 20 cases run twice, with Gemini’s default high reasoning effort. Cost includes both models. From the <a href={`${BOARD}/refresh-pages`}>page refresh leaderboard</a>, December 30, 2026.</>}>
      <Bars max={205} rows={[
        {label: 'LLM alone', value: 205, text: '205,000'},
        {label: 'With hs-decide-1-flash', value: 23, text: '23,000', ours: true},
      ]} />
      <div className={styles.refresh}>
        <span className={styles.columnHead}>Per refresh</span>
        <span className={styles.columnHead}>LLM alone</span>
        <span className={styles.columnHead}>With hs-decide-1-flash</span>
        {rows.map(([label, alone, ours]) => (
          <React.Fragment key={label}>
            <span>{label}</span>
            <span>{alone}</span>
            <b>{ours}</b>
          </React.Fragment>
        ))}
      </div>
    </Figure>
  );
}

const PAIRS = [
  {llm: 'gemini-4-hydrogen', calls: [5.5, 2.9], passed: [185, 191], cost: [701.51, 312.17]},
  {llm: 'gemini-3.8-flash', calls: [4.5, 3.0], passed: [187, 190], cost: [214.7, 116.02]},
  {llm: 'muse-glimmer-1.5', calls: [4.9, 2.9], passed: [172, 186], cost: [49.63, 25.79]},
  {llm: 'gemini-3.1-flash-lite', calls: [4.4, 3.1], passed: [181, 181], cost: [42.46, 22.01]},
  {llm: 'claude-haiku-5.5', calls: [4.7, 3.1], passed: [185, 187], cost: [34.53, 21.23]},
  {llm: 'mistral-5-nano', calls: [5.2, 3.1], passed: [189, 187], cost: [26.57, 17.3]},
  {llm: 'deepseek-v4.1-flash', calls: [5.2, 3.4], passed: [174, 181], cost: [19.23, 18.03]},
  {llm: 'qwen4-35b-a3b', calls: [4.8, 3.1], passed: [184, 191], cost: [17.79, 17.68]},
  {llm: 'gpt-6-luna', calls: [4.6, 3.1], passed: [178, 182], cost: [17.7, 11.19]},
  {llm: 'gemma-4-26b-a4b', calls: [4.5, 3.2], passed: [159, 168], cost: [15.55, 11.63]},
  {llm: 'deepseek-v4.1-flash-1214', calls: [4.8, 3.0], passed: [187, 189], cost: [14.4, 13.89]},
  {llm: 'glm-5.3-flash', calls: [6.7, 3.5], passed: [157, 183], cost: [8.69, 9.33]},
];
const MOST_CALLS = 7;

/** Every LLM on the public leaderboard that was run alone and with the decision model. */
export function LeaderboardChart() {
  const at = (v: number) => `${(v / MOST_CALLS) * 100}%`;
  return (
    <Figure title="Twelve LLMs, alone and with hs-decide-1-flash" note={<>Average LLM calls per attempt, on a track from 0 to {MOST_CALLS}. Passed is out of 208 attempts. Cost covers 1,000 runs of each of the four operations, decision calls included. From the <a href={`${BOARD}/all-operations`}>all-operations leaderboard</a>, December 30, 2026.</>}>
      <div className={styles.legend}>
        <span><i className={styles.swatchOld} /> LLM alone</span>
        <span><i className={styles.swatchOurs} /> With hs-decide-1-flash</span>
      </div>
      <div className={styles.board}>
        <span className={styles.columnHead}>LLM</span>
        <span className={styles.columnHead}>LLM calls</span>
        <span className={styles.columnHead}>Passed</span>
        <span className={styles.columnHead}>Cost</span>
        {PAIRS.map(({llm, calls, passed, cost}) => (
          <React.Fragment key={llm}>
            <code>{llm}</code>
            <span className={styles.boardCalls} title={`${llm}: ${calls[0].toFixed(1)} calls alone, ${calls[1].toFixed(1)} with hs-decide-1-flash`}>
              <span className={styles.boardTrack}>
                <i style={{left: at(calls[1]), width: `calc(${at(calls[0])} - ${at(calls[1])})`}} />
                <b className={styles.dotOld} style={{left: at(calls[0])}} />
                <b className={styles.dotOurs} style={{left: at(calls[1])}} />
              </span>
              <span>{calls[0].toFixed(1)} → <span className={styles.after}>{calls[1].toFixed(1)}</span></span>
            </span>
            <span className={styles.boardCell}>{passed[0]} → <span className={styles.after}>{passed[1]}</span></span>
            <span className={styles.boardCell}>${cost[0].toFixed(2)} → <span className={styles.after}>${cost[1].toFixed(2)}</span></span>
          </React.Fragment>
        ))}
      </div>
    </Figure>
  );
}
