import React from 'react';
import {AbsoluteFill, Audio, Composition, Img, Sequence, interpolate, registerRoot, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import type {CalculateMetadataFunction} from 'remotion';
import {getAudioDurationInSeconds} from '@remotion/media-utils';
import data from './data.json';
import narration from './narration.json';
import './style.css';

const fps = 30;
const sampleRate = 24000;
const titles = ['The weekly promo', 'Test Something Real', 'AI Agent', 'Self-hosted Retail Edition', 'Agent Skill', 'The next idea'];
const {cloud, agent, retail, skill} = data;
const comma = (n: number) => n.toLocaleString('en-US');
const pct = (n: number) => `${n > 0 ? '+' : n < 0 ? '−' : ''}${(Math.abs(n) * 100).toFixed(2)}%`;
const metrics = ['Revenue', 'Gross margin', 'Store visits'];
const audioPath = (index: number) => staticFile(`audio/${index}.wav`);
const palette = {mint:'#b7d98a', red:'#ff9e91', blue:'#87beff', orange:'#ffab72', line:'#3b4a3c', ground:'#151e1a'};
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
function Count({value}: {value:number}) {
  const frame = useCurrentFrame();
  return <>{comma(Math.round(value * interpolate(frame,[0,135],[0,1],{extrapolateRight:'clamp'})))}</>;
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
      {counts && <div className="small exposure"><strong className={i?'orange':'blue'}><Count value={cloud.arms[i]}/></strong> exposed shoppers</div>}
    </div>
  </Reveal>)}</div>;
}
function Interval({metric, index}: {metric:typeof cloud.metrics[number];index:number}) {
  const frame=useCurrentFrame();
  const t=ease(frame-6*index);
  const x=(v:number)=> 350+v*900*t;
  const color=index===1?palette.red:index===0?palette.orange:palette.blue;
  return <svg viewBox="0 0 460 55" width="100%" height="92" aria-label="Confidence interval">
    <path d="M12 27H445" stroke={palette.line} strokeWidth="3"/>
    <path d="M350 5v44" stroke="#a3aca1" strokeWidth="2" strokeDasharray="4 4"/>
    <path d={`M${x(metric.ci_low)} 17v20m0-10H${x(metric.ci_high)}m0-10v20`} stroke={color} strokeWidth="5" fill="none"/>
    <rect x={x(metric.lift)-6} y="21" width="12" height="12" fill={color}/>
  </svg>;
}
function TrackOne({beat}: {beat:number}) {
  if (beat===0) return <><Header label="Track 1 · Experiment rehearsal" title={titles[1]}/>
    <Terminal label="examples/weekly_promo.yaml" value={`flag_key: ${cloud.flag}\nhypothesis: increase revenue per exposed shopper\ncontrol: ${cloud.offers[0]}\nchallenger: ${cloud.offers[1]}\nguardrail: gross margin tolerance ${Math.abs(cloud.tolerance*100)}%\nsecondary: store visits`}/>
    <div className="status accent">Define success before the first exposure</div></>;
  if (beat===1) return <><Header label="Flagsmith assigns the offer" title={cloud.flag}/><Offers counts/>
    <div className="small">Synthetic shoppers calibrated on dunnhumby baskets</div></>;
  if (beat===2) return <><Header label={`Flagsmith Cloud · Experiment #${cloud.id}`} title="The challenger costs more"/>
    <div className="grid3">{cloud.metrics.map((m,i)=><Reveal key={metrics[i]} delay={i*8}><div className="panel stack">
      <div className="label">{metrics[i]}</div><div className={`big ${i===1?'red':i===0?'orange':'blue'}`}>{pct(m.lift)}</div>
      <Interval metric={m} index={i}/><div className="small">{cloud.confidence*100}% CI [{pct(m.ci_low)}, {pct(m.ci_high)}]</div>
    </div></Reveal>)}</div><Reveal delay={31}><div className="status red">FAIL · Gross margin guardrail</div></Reveal></>;
  return <><Header label="Experiment decision" title="Don’t ship"/><Reveal><div className="status accent">✓ {cloud.flag} → control</div></Reveal>
    <div className="grid3">
      <Reveal delay={8}><Card label={`A/A check #${cloud.aa}`} value="CIs cover 0" detail="Same promotion in both arms"/></Reveal>
      <Reveal delay={18}><Card label="Flagsmith vs local" value="Exact match" detail="Counts, means and point lifts"/></Reveal>
      <Reveal delay={28}><Card label="Robustness" value={`${cloud.held} / ${cloud.robustnessRuns}`} detail="Runs withheld a ship recommendation"/></Reveal>
    </div></>;
}
function TrackTwo({beat}: {beat:number}) {
  if (beat===0) return <><Header label="Track 2 · AI Agent" title="Rehearse the alternatives"/>
    <div className="table"><div className="row label"><span>Gemini proposal</span><span>Verdict</span><span>Revenue</span><span>Margin CI low</span></div>
      {agent.rank.map(([id,offer,verdict,lift,ci],i)=><Reveal key={id} delay={12+i*12}><div className={`row ${i===0?'selected':''}`}>
        <strong>{offer}</strong><span>{verdict}</span><span>{lift}</span><span>{ci}</span>
      </div></Reveal>)}</div></>;
  if (beat===1) return <><Header label="Top-ranked rehearsal candidate" title={agent.winner}/><div className="split">
    <Card label="Required shoppers" value={<Count value={agent.required_shoppers}/>} tone="accent"/>
    <Card label="Required days" value={<Count value={agent.required_days}/>} tone="accent"/></div>
    <Terminal label="Rehearsal proposal · plan binding" value={`sha256 ${agent.rehearsalHash}`}/></>;
  if (beat===2) return <><Header label="Operator approval · Smoke" title="Bind approval to the draft"/>
    <Terminal label="Shopfloor agent · smoke plan" value={`> approve ${agent.stale}\n  Refused: old approval hash\n\n> approve ${agent.approved}\n  Frank approved this draft`}/>
    <div className="split"><Reveal delay={35}><div className="status red">⊘ OLD HASH REFUSED</div></Reveal>
      <Reveal delay={88}><div className="status accent">✓ HUMAN APPROVAL</div></Reveal></div></>;
  return <><Header label="Flagsmith Smoke test" title={`Draft experiment #${agent.draft}`}/>
    <div className="grid3"><Card label="Draft created" value={`${agent.seconds.toFixed(2)} s`} tone="accent"/>
      <Card label="Official CLI readback" value="✓ Verified" detail="Created · awaiting start"/>
      <Card label="Cleanup" value={`${agent.deleted} / ${agent.gone}`} detail="Delete accepted / resources absent"/></div>
    <Terminal label="CLI readback · selected fields" value={`{ "id": ${agent.draft}, "status": "created", "started_at": null }`}/></>;
}
function Shot({file, children}: React.PropsWithChildren<{file:string}>) {
  const frame=useCurrentFrame();
  const {durationInFrames}=useVideoConfig();
  const consoleShot=file==='retail-console';
  const zoom=interpolate(frame,[0,durationInFrames],[1,1.065]);
  return <div className="shot">
    <div className="shotViewport">
      <Img src={staticFile(`screens/${file}.png`)} style={{
        transform:`translateY(${consoleShot?-178:-320}px) scale(${zoom})`, transformOrigin:consoleShot?'73% 15%':'55% 16%',
      }}/>
    </div>
    <div className="shotCallouts">{children}</div>
  </div>;
}
function TrackThree({beat}: {beat:number}) {
  if (beat===0) return <><Header label="Track 3 · GCP virtual machine" title={titles[3]}/>
    <Terminal label="Deploy on the VM" value={`$ ${retail.compose}\n\n[ready] Flagsmith\n[ready] Postgres\n[ready] ClickHouse\n[ready] Retail Console`}/>
    <Reveal delay={48}><div className="flow">{['Flagsmith','Postgres','ClickHouse','Console'].map(service=><div key={service} className="chip accent">▪ {service}</div>)}</div></Reveal></>;
  if (beat===1) return <><Header label="Retail operations" title="Target, schedule, pause"/>
    <Shot file="retail-console">
      <div><b className="accent">Store map</b><span>Region · format · loyalty · basket</span></div>
      <div><b className="orange">Emergency pause</b><span>Confirm before engaging the kill switch</span></div>
      <div><b className="blue">Promo calendar</b><span>Schedule upcoming offers</span></div>
    </Shot></>;
  if (beat===2) return <><Header label="Self-hosted Flagsmith" title={`Experiment #${retail.id}`}/>
    <Shot file="flagsmith-dashboard">
      <div><b className="accent">{cloud.flag}</b><span>Retail Store feature flag</span></div>
      {retail.arms.map((arm,i)=><div key={i}><b className={i?'orange':'blue'}>{arm}</b>
        <span>{i?'Challenger exposures':'Control exposures'}</span></div>)}
    </Shot></>;
  return <><Header label={`GCP rehearsal · Experiment #${retail.id}`} title="Same verdict as Cloud"/>
    <div className="split">{retail.metrics.map(([lift,ci],i)=><Reveal key={lift} delay={i*12}>
      <Card label={metrics[i]} value={lift} detail={`CI ${ci}`} tone={i?'red':'orange'}/></Reveal>)}</div>
    <Reveal delay={35}><div className="status red">FAIL · Keep the control offer</div></Reveal></>;
}
function TokenBars() {
  const frame=useCurrentFrame();
  const values=[skill.jsonTokens,skill.jqTokens,skill.skillTokens];
  return <svg width="100%" height="330" viewBox="0 0 1710 330" aria-label="Token benchmark">
    {['Full JSON','--jq projection','SKILL.md'].map((label,i)=>{
      const width=1040*values[i]/Math.max(...values)*ease(frame-8*i);
      const y=75+i*95;
      return <g key={label}><text x="26" y={y} fill="#f1eadb" fontSize="31">{label}</text>
        <rect x="360" y={y-33} width="1040" height="40" fill={palette.line}/>
        <rect x="360" y={y-33} width={width} height="40" fill={[palette.blue,palette.mint,palette.orange][i]}/>
        <text x="1440" y={y} fill="#f1eadb" fontSize="34">{comma(values[i])}</text>
      </g>;
    })}
  </svg>;
}
function TrackFour({beat}: {beat:number}) {
  if (beat===0) return <><Header label="Track 4 · Agent Skill" title={titles[4]}/>
    <Card label="Flagsmith · Prove it works" value="SKILL.md" detail="Read context and results through the official CLI" tone="accent"/>
    <Terminal label="Read only · project and environment" value={`$ ${skill.commands[0]}`}/></>;
  if (beat===1) return <><Header label="Manifest approval" title="Two gates for changing state"/>
    <div className="split"><Reveal delay={12}><Card label="Before running traffic" value="Approve start" detail="Review the start plan and hash"/></Reveal>
      <Reveal delay={32}><Card label="After reviewing results" value="Approve rollout" detail="Review a separate rollout manifest"/></Reveal></div>
    <Reveal delay={55}><div className="status red">⊘ MUTATED PAYLOAD REFUSED · Manifest hash mismatch</div></Reveal></>;
  if (beat===2) return <><Header label={`Smoke canary · Experiment #${skill.id}`} title="Winning banner rolled out"/>
    <Card label="Verified allocation · CLI and SDK" value={<><Count value={skill.weight}/>%</>} detail="free_shipping_banner" tone="accent"/>
    <Terminal label="Verify the flag on a new identity" value={`$ ${skill.commands[1]}\n{ "enabled": true, "value": "free_shipping_banner" }`}/></>;
  return <><Header label="Measured stdout · matching Smoke reads" title={`−${skill.savings}% output tokens with --jq`}/>
    <div className="panel"><TokenBars/></div><div className="small">Tokenizer · o200k_base</div></>;
}
const steps=['Rehearse','Test','Decide','Approve','Ship','Next idea'];
function Loop({beat}: {beat:number}) {
  const frame=useCurrentFrame();
  const {durationInFrames}=useVideoConfig();
  const progress=beat===0?5*frame/durationInFrames:5+frame/durationInFrames;
  const angle = (index:number) => Math.PI*2*index/steps.length - Math.PI/2;
  const position=(index:number)=>[480+225*Math.cos(angle(index)),290+225*Math.sin(angle(index))];
  const [cursorX,cursorY]=position(progress);
  return <><Header label="The full loop" title={beat===0?'From idea to evidence':'Back to the shop floor'}/>
    <div className="split" style={{gridTemplateColumns:'1.3fr 1fr',alignItems:'center'}}>
      <svg width="955" height="520" viewBox="0 0 955 580" aria-label="Experiment cycle">
        <circle cx="480" cy="290" r="225" stroke={palette.line} strokeWidth="5" fill="none"/>
        <circle cx="480" cy="290" r="225" stroke={palette.mint} strokeWidth="5" fill="none" pathLength="6"
          strokeDasharray={`${progress} 6`} transform="rotate(-90 480 290)"/>
        {steps.map((step,i)=>{
          const [x,y]=position(i);
          return <g key={step}><rect x={x-78} y={y-21} width="156" height="42" fill={palette.ground} stroke={progress>=i?palette.mint:palette.line} strokeWidth="2"/>
            <text x={x} y={y+7} fill={progress>=i?palette.mint:'#f1eadb'} fontSize="22" textAnchor="middle">{step}</text></g>;
        })}
        <rect x={cursorX-6} y={cursorY+24} width="12" height="12" fill={palette.orange}/>
      </svg>
      <Reveal><div className="panel stack"><div className="eyebrow">Shopfloor Lab</div>
        <div className="mid accent">{data.repo}</div><div className="small">Replay the experiments and inspect the evidence.</div></div></Reveal>
    </div></>;
}
function Hook({beat}: {beat:number}) {
  return beat<2
    ? <><Header label="Two signs in the window" title={beat===0?'What should we run this week?':'Which offer would you choose?'}/><Offers/></>
    : <div className="heroBlock"><div className="eyebrow">Toggle Wars · Shopfloor Lab</div>
      <h1 className="hero">A promo that looks good<br/> can still lose <span className="orange">money.</span></h1></div>;
}

const scenes=[Hook,TrackOne,TrackTwo,TrackThree,TrackFour,Loop];
const cueFrame=(sample:number)=>Math.ceil(sample*fps/sampleRate);
const chapterStages=[0,1,0,1,3,5];

function Chapter({index, duration}: {index:number;duration:number}) {
  const frame=useCurrentFrame();
  const cues=narration[index];
  const beats=cues.filter((cue,i)=>i===0 || cue.beat!==cues[i-1].beat);
  const active=cues.reduce((current,cue)=>cueFrame(cue.sample)<=frame?cue:current,cues[0]);
  const stage=index===1 && active.beat>=3 ? 2
    : index===2 && active.beat>=2 ? (active.beat===2?3:4)
    : index===3 && active.beat>=3 ? 2
    : index===4 && active.beat>=2 ? 4
    : index===5 && active.beat===0 ? Math.min(4,cues.indexOf(active))
    : chapterStages[index];
  const Scene=scenes[index];
  const transition=interpolate(Math.min(frame,duration-1-frame),[0,12],[.82,1],{extrapolateRight:'clamp'});
  return <>
    <Audio src={audioPath(index)}/>
    <div className="mast"><div className="brand"><i/>SHOPFLOOR LAB</div><div>{titles[index]}</div>
      <div className="loopProgress"><span>{steps[stage]}</span><div className="progress">
        {steps.map((step,i)=><b key={step} className={i===stage?'current':i<stage?'complete':''}/>)}
      </div></div>
    </div>
    {beats.map((cue,i)=>{
      const start=cueFrame(cue.sample);
      const end=i+1===beats.length?duration:cueFrame(beats[i+1].sample);
      return <Sequence key={cue.beat} from={start} durationInFrames={end-start} name={`Beat ${cue.beat+1}`}>
        <div className="stage" style={{opacity:transition}}><Scene beat={cue.beat}/></div>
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
