import { useEffect, useRef, useState } from 'react';
import Bloom from './Bloom';

export function Brand() {
  return <a className="brand" href="#home" aria-label="ShaadiSync home">
    <svg viewBox="-20 -20 40 40" width="37" height="37" aria-hidden="true">
      {Array.from({length: 12}, (_, i) => <ellipse key={i} transform={`rotate(${i*30})`} cy="-11" rx="2.9" ry="8" fill="#cc481c"/>)}
      <circle r="3" fill="#cc481c"/>
    </svg>ShaadiSync
  </a>;
}

function Arrow({down}) {
  return <svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true" style={{transform:down?'rotate(90deg)':''}}><path d="M3 12h17m-7-7 7 7-7 7"/></svg>;
}

const scenes = [
  ['A place for', 'every guest.', 'Plan your winter wedding seating around warm tables, wheelchair access and the people who belong together.'],
  ['400 guests.', '42 tables.', 'Explore a sample wedding with 420 seats. Mark the warm tables, verify accessible routes and choose who needs to sit together.'],
  ['Plans change.', 'Seats shift.', 'A heater fails or a family arrives late. Repair the plan, see who moved and approve the changes before guests sit down.'],
];
const questions = [
  ['Can I try it without a guest list?', 'Yes. Open the planner to explore a sample winter wedding with fictional guest IDs. Choose Optimize to generate your first seating plan.'],
  ['How do I use my own venue?', 'Choose Upload input in the planner. Add your guests.csv and venue.json files, plus an optional relationships.json file for conflicts, caregivers and friends.'],
  ['What if there aren’t enough suitable seats?', 'The planner flags shortages such as missing warm wheelchair spaces. You can adjust the venue and try again. Only validated plans can be approved.'],
  ['How does a late RSVP affect the plan?', 'Add a late RSVP, then choose Repair. The planner starts from the approved seating plan when available and gives priority to keeping seated guests in place.'],
];

export default function Landing() {
  const story = useRef(null);
  const [index, setIndex] = useState(0);
  const [reduced, setReduced] = useState(() => sessionStorage.getItem('flower-motion') === 'off' ||
    (sessionStorage.getItem('flower-motion') !== 'on' && matchMedia('(prefers-reduced-motion: reduce)').matches));
  useEffect(() => {
    const media = matchMedia('(prefers-reduced-motion: reduce)');
    const change = () => setReduced(media.matches);
    media.addEventListener('change', change);
    return () => media.removeEventListener('change', change);
  }, []);
  const go = (n) => {
    const root = story.current;
    const step = (root.offsetHeight - root.firstElementChild.offsetHeight) / 2;
    window.scrollTo({ top: step * n, behavior: reduced ? 'instant' : 'smooth' });
  };
  return <main className="welcome">
    <div className="story" ref={story} id="home">
      <div className="scene">
        <header className="mast"><Brand/>
          <nav><button onClick={() => go(1)}>How it works</button><a href="#faq">FAQs</a></nav>
          <a className="action dark" href="#planner">Open planner <Arrow/></a>
        </header>
        <div className="feature">
          <div className="intro">
            <div className={reduced ? 'scene-copy reduced' : 'scene-copy'}>
              {scenes.map(([first, second, body], i) => (
                <div key={first} aria-hidden={i !== index}>
                  <h1 style={{ '--offset': `var(--line${i})` }}>
                    {[first, second].map(line => <span key={line} className="line-window">
                      <span style={{transform: reduced ? 'none' : 'translateY(var(--offset))'}}>{line}</span>
                    </span>)}
                  </h1>
                  <p>{body}</p>
                </div>
              ))}
            </div>
            <a className="action main-action" href="#planner">Try the sample wedding <Arrow/></a>
          </div>
          <div className="art"><Bloom onScene={setIndex} reduced={reduced}/></div>
        </div>
        <div className="footline">
          <button onClick={() => index === 2 ? document.getElementById('faq').scrollIntoView() : go(index+1)}><Arrow down/>{index === 2 ? 'Common questions' : 'Scroll to explore'}</button>
          <div className="steps">{['The wedding','Seating','Repair'].map((label,i)=><button key={label} aria-label={label} aria-pressed={index===i} onClick={()=>go(i)}><span/></button>)}</div>
          <button className="motion-control" aria-pressed={!reduced} onClick={() => {
            sessionStorage.setItem('flower-motion', reduced ? 'on' : 'off');
            setReduced(!reduced);
          }}>{reduced ? 'Enable particles' : 'Reduce motion'}</button>
        </div>
      </div>
    </div>
    <section id="faq">
      <h2>Common<br/> questions</h2>
      <div>{questions.map(([q,a])=><details key={q}><summary>{q}</summary><p>{a}</p></details>)}</div>
    </section>
    <footer><Brand/><a className="action dark" href="#planner">Open planner <Arrow/></a></footer>
  </main>;
}
