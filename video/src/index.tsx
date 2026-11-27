import React from 'react';
import {AbsoluteFill, Audio, Composition, Img, Sequence, interpolate, registerRoot, spring, staticFile, useCurrentFrame} from 'remotion';
import type {CalculateMetadataFunction} from 'remotion';
import {getAudioDurationInSeconds} from '@remotion/media-utils';
import data from './data.json';
import narration from './narration.json';
import './style.css';

const fps = 30;
const sampleRate = 24000;
const titles = ['The weekly promo', 'Rehearse the offer', 'Find the next offer', 'Hand off the workflow', 'Run it in your own stores', 'The next idea'];
const {cloud, agent, retail, skill} = data;
const comma = (n: number) => n.toLocaleString('en-US');
const pct = (n: number) => `${n > 0 ? '+' : n < 0 ? '−' : ''}${(Math.abs(n) * 100).toFixed(2)}%`;
const metrics = ['Revenue', 'Gross margin', 'Store visits'];
const audioPath = (index: number) => staticFile(`audio/${index}.wav`);
const palette = {mint:'#b7d98a', blue:'#87beff', orange:'#ffab72'};
type Props = {durations: number[]};

const calculateMetadata: CalculateMetadataFunction<Props> = async () => {
  const durations = await Promise.all(narration.map(async (_, index) =>
    Math.ceil(await getAudioDurationInSeconds(audioPath(index)) * fps)));
  return {durationInFrames: durations.reduce((sum, duration) => sum + duration, 0), props: {durations}};
};

const ease = (frame: number) => spring({frame, fps, config:{damping:22, stiffness:96, mass:.85}});
function Reveal({children, delay = 0}: React.PropsWithChildren<{delay?: number}>) {
  const t = ease(useCurrentFrame() - delay);
  return <div style={{opacity:.82 + .18*t, transform:`translateY(${(1-t)*19}px)`}}>{children}</div>;
}
function Header({label, title}: {label:string; title:string}) {
  return <Reveal><div className="eyebrow">{label}</div><h1 className="title">{title}</h1></Reveal>;
}
function Terminal({label, value}: {label:string; value:string}) {
  const frame = useCurrentFrame();
  return <div className="terminal"><div className="label">{label}</div>
    <pre>{value}{frame % 24 < 15 ? ' ▪' : ''}</pre></div>;
}
function Card({label, value, detail, tone = ''}: {label:string;value:React.ReactNode;detail?:string;tone?:string}) {
  return <div className="panel stack"><div className="label">{label}</div>
    <div className={`big ${tone}`}>{value}</div>{detail && <div className="small">{detail}</div>}</div>;
}

function Store({index, traffic = false}: {index:number;traffic?:boolean}) {
  const frame = useCurrentFrame();
  const color = index ? palette.orange : palette.blue;
  return <svg viewBox="65 5 650 230" width="100%" className="storefront" shapeRendering="crispEdges" aria-label="Pixel storefront">
    <rect width="780" height="235" fill="#2b4134"/>
    <path d="M0 172H780V235H0Z" fill="#3e5142"/>
    <path d="M0 210H780" stroke="#8f9b7770" strokeWidth="3" strokeDasharray="16 20"/>
    {[46,116,658,722].map(x=><g key={x}><rect x={x} y="119" width="10" height="45" fill="#715b42"/><path d={`M${x-15} 124v-24h8v-14h25v14h8v24z`} fill="#68815c"/></g>)}
    <rect x="181" y="48" width="420" height="132" fill="#141d17"/>
    <rect x="190" y="54" width="402" height="119" fill="#d0bd9c"/>
    <rect x="174" y="38" width="434" height="23" fill={color}/>
    <rect x="174" y="64" width="434" height="24" fill="#f1eadb"/>
    {Array.from({length:12},(_,i)=><rect key={i} x={174+i*36} y="64" width="18" height="24" fill={color}/>)}
    <path d="M212 105h128v46H212zm230 0h128v46H442zm-75-1h52v69h-52z" fill="#344c47"/>
    <path d="M275 105v46m230-46v46m-112-47v69" stroke="#a0ad89" strokeWidth="4"/>
    {traffic && Array.from({length:13},(_,i)=>{
      const t=((frame+i*37+index*13)%235)/235;
      const approach = Math.min(1,t/.8);
      const x = interpolate(approach,[0,1],[i%2 ? 770 : 5,393]);
      const y = interpolate(t,[0,.77,1],[220,213,161]);
      const stride = Math.floor(frame/5+i)%2;
      return <g key={i} opacity={Math.min(1,t*30,(1-t)*18)} transform={`translate(${Math.round(x)} ${Math.round(y)}) scale(1.3)`}>
        <rect x="-4" y="-14" width="10" height="8" fill="#e9c8a5"/><rect x="-7" y="-6" width="17" height="13" fill={i%3 ? color : palette.mint}/><path d={stride ? "M-7 7h5v7h-5zm13-2h5v7h-5z" : "M-3 5h5v7h-5zm5 2h5v7h-5z"} fill="#101813"/>
      </g>;
    })}
  </svg>;
}
function Offers({counts=false}: {counts?:boolean}) {
  return <div className="split">{cloud.offers.map((offer,i)=><Reveal key={offer} delay={i*6}>
    <div className={`offer panel ${i ? 'orange' : 'blue'}`}>
      <div className="label">{i ? 'Challenger' : 'Control'}</div><div className="mid">{offer}{i && !counts ? '!' : ''}</div>
      <Store index={i} traffic/>
      {counts && <div className="small exposure"><strong className={i?'orange':'blue'}>{comma(cloud.arms[i])}</strong> exposed shoppers</div>}
    </div>
  </Reveal>)}</div>;
}
function EvidenceImage({file, alt}: {file:string; alt:string}) {
  return <div className={`evidenceImage ${file}`}>
    <Img src={staticFile(`screens/${file}.png`)} alt={alt}/>
  </div>;
}

function Rehearse({beat}: {beat:number}) {
  if (beat===0) return <><Header label="Calibrated on dunnhumby baskets" title="Replay the town"/>
    <EvidenceImage file="replay-town" alt="Shopfloor's browser replay of the synthetic town"/>
  </>;
  if (beat===1) return <><Header label={`Flagsmith Cloud · Experiment #${cloud.id}`} title="Give each shopper an offer"/><Offers counts/></>;
  if (beat===2) return <><Header label={`Flagsmith Cloud · Experiment #${cloud.id}`} title="Don’t ship"/>
    <div className="grid3">{cloud.metrics.map((m,i)=><Reveal key={metrics[i]} delay={i*6}>
      <Card label={metrics[i]} value={pct(m.lift)} detail={`${cloud.confidence*100}% CI [${pct(m.ci_low)}, ${pct(m.ci_high)}]`} tone={i===1?'red':i===0?'orange':'blue'}/>
    </Reveal>)}</div>
    <div className="status red">Margin guardrail breached · {cloud.flag} returned to control</div>
  </>;
  return <><Header label="Checks on the decision" title="Why trust the rehearsal?"/>
    <div className="grid3">
      <Card label={`A/A check #${cloud.aa}`} value="CIs cover 0" detail="Same promotion in both arms"/>
      <Card label="Flagsmith vs local" value="Exact match" detail="Counts, means and point lifts"/>
      <Card label="Robustness" value={`${cloud.held} / ${cloud.robustnessRuns}`} detail="Runs withheld a ship recommendation"/>
    </div>
  </>;
}

function SmokeMetrics({focus}: {focus:number}) {
  return <div className="grid3">{agent.metrics.map(([lift,low,high],i)=>
    <Card key={metrics[i]} label={metrics[i]} value={`${lift}%`} detail={`CI [${low}%, ${high}%]`} tone={i===focus?'accent':''}/>
  )}</div>;
}

function Alternatives({beat}: {beat:number}) {
  if (beat===0) return <><Header label="Gemini → Rehearse → Rank" title="What should we try instead?"/>
    <div className="table">{agent.rank.map(([offer,verdict],i)=><Reveal key={offer} delay={i*7}>
      <div className={`row rankRow ${i===0?'selected':''}`}><strong>{offer}</strong><span>{verdict}</span></div>
    </Reveal>)}</div>
  </>;
  if (beat===1) return <><Header label="Selected offer · Multibuy" title="Bind the plan to a hash"/>
    <div className="split">
      <Card label="Required exposed shoppers" value={agent.required_shoppers} tone="accent"/>
      <Card label="Days at simulated pace" value={agent.required_days} tone="accent"/>
    </div>
    <Terminal label="SHA-256 · proposal" value={agent.approved}/>
  </>;
  if (beat===2) return <><Header label={`GitHub issue #${agent.issue}`} title="A human approves the plan"/>
    <Terminal label="Earlier Smoke apply · refused" value={`approve ${agent.stale}\nConsumed hash`}/>
    <div className="panel approval">
      <div className="label accent">Approved · @Xuefeng-Zhu</div>
      <div className="link">{data.repo}/issues/{agent.issue}#issuecomment-{agent.comment}</div>
      <div className="small">Hark posted the comment on Frank’s explicit instruction.</div>
    </div>
  </>;
  if (beat===3) return <><Header label={`Flagsmith Smoke · Experiment #${agent.id}`} title="Start the experiment"/>
    <div className="split">
      <Card label="Approve and start" value={`${agent.seconds.toFixed(2)} s`} detail="Experiment created and running" tone="accent"/>
      <Card label="Synthetic traffic" value={agent.shoppers} detail="Generated shoppers"/>
    </div>
    <div className="status">Flagsmith exposures · {agent.arms[0]} control / {agent.arms[1]} treatment</div>
  </>;
  return <><Header label={`Flagsmith Smoke · Experiment #${agent.id}`} title={beat===4?'The margin guardrail clears':'Inconclusive: closed with control'}/>
    <SmokeMetrics focus={beat===4?1:0}/>
    <div className={`status ${beat===4?'accent':'orange'}`}>{beat===4
      ? `Margin lower bound ${agent.metrics[1][1]}% vs. ${agent.limit}% limit · kill switch stays off`
      : `Revenue inconclusive · power plan calls for ${agent.required_shoppers} exposures`}</div>
  </>;
}

function Skill({beat}: {beat:number}) {
  if (beat===0) return <><Header label="Portable experiment workflow" title="Any agent can run the loop"/>
    <Terminal label="Agent Skill · Prove it works" value="skills/flagsmith-prove-it-works/SKILL.md"/>
    <div className="status accent">Official Flagsmith CLI · inspect, plan, approve, verify</div>
  </>;
  if (beat===1) return <><Header label="Separate manifest approvals" title={`${skill.gates} gates for live changes`}/>
    <div className="grid3">
      <Card label="Before traffic" value="Enroll" detail="Approve the start manifest"/>
      <Card label="After the decision" value="Roll out" detail="Approve the winner allocation"/>
      <Card label="After verification" value="Retire" detail="Approve retirement of the losing arm"/>
    </div>
    <div className="status red">Tampered rollout payload refused · hash mismatch</div>
  </>;
  if (beat===2) return <><Header label={`Synthetic canary · Smoke #${skill.id}`} title="The winning banner ships"/>
    <div className="split">
      <Card label="Flagsmith allocation" value={`${skill.weight}%`} detail="loyalty_banner" tone="accent"/>
      <Card label="SDK readback" value="Verified" detail="Local + remote · prior control, prior treatment, new identity"/>
    </div>
  </>;
  return <><Header label="Measured token cost" title="Keep the CLI output small"/>
    <div className="split">
      <Card label="Live Smoke proof" value={skill.tokens} detail="Skill plus recorded command output" tone="accent"/>
      <Card label="Paired read benchmark" value={`−${skill.savings}%`} detail="Output tokens with jq projection" tone="blue"/>
    </div>
  </>;
}

function Stores({beat}: {beat:number}) {
  if (beat===0) return <><Header label="Self-hosted on Google Cloud" title="Run it in your own stores"/>
    <EvidenceImage file="retail-console" alt="Live Retail Edition console"/>
    <div className="flow"><span className="chip">Store segments</span><span className="chip">Promo calendar</span></div>
  </>;
  if (beat===1) return <><Header label="Live staging · SDK readback" title="Pause every store promo"/>
    <div className="table probeTable">
      <div className="row label"><span>Store probe</span><span>Baseline</span><span>Paused</span><span>Restored</span></div>
      {retail.probes.map(([name,before,paused,after])=><div key={name} className="row">
        <strong>{name}</strong><span>{before}</span><span className="orange">{paused}</span><span className="accent">{after}</span>
      </div>)}
    </div>
    <div className="status accent">Kill switch engaged and verified · original assignments restored</div>
  </>;
  return <><Header label={`Self-hosted Flagsmith · Experiment #${retail.id}`} title="Same verdict as Cloud"/>
    <div className="split">{retail.metrics.map(([lift,ci],i)=><Card key={lift} label={metrics[i]} value={lift} detail={`CI ${ci}`} tone={i?'red':'orange'}/>)}</div>
    <div className="status red">Margin guardrail breached · keep control</div>
  </>;
}

const steps=['Idea','Rehearse','Test','Decide','Approve','Ship / kill','Next idea'];
function Loop({beat}: {beat:number}) {
  return <><Header label="Shopfloor Lab" title={beat===0?'From idea to evidence':'Back to the shop floor'}/>
    <div className="loopLine">{steps.map((step,i)=>
      <React.Fragment key={step}>{i>0 && <span aria-hidden="true">→</span>}<div className="chip">{step}</div></React.Fragment>
    )}</div>
    <div className="panel approval"><div className="mid accent">{data.repo}</div>
      <div className="small">Replay the experiments and inspect the evidence.</div></div>
  </>;
}

function Hook({beat}: {beat:number}) {
  return beat<2
    ? <><Header label="The weekly promo" title={beat===0?'A new sign in the window':'Which offer would you choose?'}/><Offers/></>
    : <div className="heroBlock"><div className="eyebrow">Toggle Wars · Shopfloor Lab</div>
      <h1 className="hero">A promo that looks good<br/> can still lose <span className="orange">money.</span></h1></div>;
}

const scenes=[Hook,Rehearse,Alternatives,Skill,Stores,Loop];
const tracks=[null,'T1','T2','T4','T3',null];
const cueFrame=(sample:number)=>Math.ceil(sample*fps/sampleRate);

function Chapter({index, duration}: {index:number;duration:number}) {
  const frame=useCurrentFrame();
  const cues=narration[index];
  const beats=cues.filter((cue,i)=>i===0 || cue.beat!==cues[i-1].beat);
  const active=cues.reduce((current,cue)=>cueFrame(cue.sample)<=frame?cue:current,cues[0]);
  const Scene=scenes[index];
  return <>
    <Audio src={audioPath(index)}/>
    <div className="mast"><div className="brand"><i/>SHOPFLOOR LAB</div><div>{titles[index]}</div>
      <div className="trackSlot">{tracks[index] && <span className="trackChip">{tracks[index]}</span>}</div>
    </div>
    {beats.map((cue,i)=>{
      const start=cueFrame(cue.sample);
      const end=i+1===beats.length?duration:cueFrame(beats[i+1].sample);
      return <Sequence key={cue.beat} from={start} durationInFrames={end-start} name={cue.text}>
        <div className="stage"><Scene beat={cue.beat}/></div>
      </Sequence>;
    })}
    <div className="caption"><span>{active.text}</span></div>
  </>;
}
function Demo({durations}: Props) {
  let from=0;
  return <AbsoluteFill className="canvas">{durations.map((duration,index)=>{
    const start=from;
    from+=duration;
    return <Sequence key={titles[index]} from={start} durationInFrames={duration} name={titles[index]}>
      <Chapter index={index} duration={duration}/>
    </Sequence>;
  })}</AbsoluteFill>;
}
registerRoot(()=> <Composition id="Shopfloor" component={Demo} fps={fps} width={1920} height={1080}
  durationInFrames={fps} defaultProps={{durations:[]}} calculateMetadata={calculateMetadata}/>);
