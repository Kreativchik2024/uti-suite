import { Component, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { createPortal } from 'react-dom';
import { gsap } from 'gsap';
import '@fontsource-variable/orbitron';
import '@fontsource-variable/exo-2';
import '@fontsource-variable/inter';
import '@fontsource-variable/jetbrains-mono';
import Scene, {system} from './Scene';

const defaults = {
    speed:1, brightness:1, glass:.8, stars:1, planets:1, ships:1, quality:'auto',
    rocks:true, debris:true, nebula:true, bloom:true, parallax:true, autoJump:false, pause:false,
};
const ranges = [
    ['speed','Скорость',.1,3,.1],['brightness','Яркость космоса',.3,1.6,.05],
    ['glass','Плотность стекла',.58,.98,.01],['stars','Звёзды',.2,1.25,.05],
    ['planets','Частота планет',.6,1.45,.05],['ships','Корабли',0,2,.1],
];
const toggles = {rocks:'Астероиды', debris:'Обломки', nebula:'Туманности', bloom:'Свечение', parallax:'Параллакс', autoJump:'Автопрыжок'};
const names=['Терра','Орион','Эгида','Арес','Гелиос','Вулкан','Ирида','Селена','Нереида','Вега'];
const key='uti.flight.v1.';
function load(k) {
    try { return JSON.parse(localStorage.getItem(key+k)) || {}; } catch { return {}; }
}
function save(k,value) {
    try { localStorage.setItem(key+k, JSON.stringify(value)); } catch { /* private browsing */ }
}
function resume() {
    let data;
    try { data=JSON.parse(sessionStorage.getItem(key+'route')); } catch { /* use last saved route */ }
    data ??= load('route');
    const result={warp:0,ready:false,rendered:false,rotation:[]};
    for (const k of ['sector','phase','time','distance','traffic']) {
        result[k]=Number.isFinite(data[k]) && data[k]>=0 ? data[k] : 0;
    }
    result.flyby=Number.isFinite(data.flyby) ? data.flyby : 0;
    if (Array.isArray(data.rotation) && data.rotation.slice(0,3).every(Number.isFinite) && data.rotation.length>=3) {
        result.restore=data.rotation.slice(0,3);
    }
    return Object.assign(result,system(Math.floor(result.sector)));
}

// Only the WebGL canvas is copied. Avoid reading pixels in the animation loop.
function saveFrame(render,flight) {
    const canvas=render?.querySelector('canvas');
    if (!flight.ready || !canvas?.width || !canvas.height) return;
    const {sector,phase,time,distance,traffic,rotation,flyby}=flight;
    const route={sector,phase,time,distance,traffic,rotation,flyby};
    save('route',route);
    try {
        sessionStorage.setItem(key+'route',JSON.stringify(route));
        const scale=Math.min(1,1440/Math.max(canvas.width,canvas.height));
        const still=document.createElement('canvas');
        still.width=Math.round(canvas.width*scale);
        still.height=Math.round(canvas.height*scale);
        const ctx=still.getContext('2d',{alpha:false});
        ctx.filter=render.style.filter;
        ctx.drawImage(canvas,0,0,still.width,still.height);
        sessionStorage.setItem(key+'still',still.toDataURL('image/jpeg',.91));
    } catch { /* The route still works if browser storage is full. */ }
}

class Boundary extends Component {
    state={failed:false};
    static getDerivedStateFromError(){ return {failed:true}; }
    render(){ return this.state.failed ? null : this.props.children; }
}

function Flight() {
    const [prefs,setPrefs]=useState(()=>({...defaults,...load('prefs')}));
    const [flight]=useState(resume);
    const [sector,setSector]=useState(flight.sector);
    const [hidden,setHidden]=useState(document.hidden);
    const [open,setOpen]=useState(false);
    const [view,setView]=useState(false);
    const [jumping,setJumping]=useState(false);
    const curtain=useRef(), timeline=useRef(), toggle=useRef(), panel=useRef(), render=useRef();
    const set=(k,v)=>setPrefs(prev=>({...prev,[k]:v}));
    const change=phase=>{
        Object.assign(flight,system(flight.sector+1),{phase});
        setSector(flight.sector);
    };
    function jump(warp=true) {
        if (timeline.current) return;
        setJumping(true);
        const half=warp ? 2.2 : .65;
        timeline.current=gsap.timeline({onComplete(){
            timeline.current=null;
            setJumping(false);
        }})
            .to(flight,{warp:warp ? 1 : 0,duration:half,ease:'power2.inOut'})
            .to(curtain.current,{opacity:1,duration:half*.42},half*.58)
            .call(()=>change(13))
            .to(curtain.current,{opacity:0,duration:half*.78})
            .to(flight,{warp:0,duration:half,ease:'power2.out'},half);
    }
    flight.jump=jump;
    useEffect(()=>{
        save('prefs',prefs);
        document.documentElement.style.setProperty('--flight-alpha',prefs.glass);
    },[prefs]);
    useEffect(()=>{
        const layer=render.current;
        const store=()=>saveFrame(layer,flight);
        const restore=e=>{
            if (!e.persisted) return;
            layer.removeAttribute('data-ready');
            Object.assign(flight,resume());
            setSector(flight.sector);
            setHidden(document.hidden);
        };
        const visibility=()=>{
            setHidden(document.hidden);
            timeline.current?.paused(document.hidden);
        };
        const escape=e=>{
            if(e.key==='Escape'){
                setView(false);
                setOpen(false);
            }
        };
        window.addEventListener('pagehide',store);
        window.addEventListener('pageshow',restore);
        document.addEventListener('visibilitychange',visibility);
        document.addEventListener('keydown',escape);
        return ()=>{
            store();
            timeline.current?.kill();
            document.documentElement.style.removeProperty('--flight-alpha');
            window.removeEventListener('pagehide',store);
            window.removeEventListener('pageshow',restore);
            document.removeEventListener('visibilitychange',visibility);
            document.removeEventListener('keydown',escape);
        };
    },[flight]);
    useEffect(()=>{
        if (!view) return;
        document.body.classList.add('flight-view');
        return ()=>document.body.classList.remove('flight-view');
    },[view]);
    useEffect(()=>{
        if (!open) return;
        const close=e=>{
            if(!panel.current?.contains(e.target) && !toggle.current?.contains(e.target)) setOpen(false);
        };
        document.addEventListener('pointerdown',close);
        return ()=>document.removeEventListener('pointerdown',close);
    },[open]);
    return <>
        <div ref={render} className="flight-render" style={{filter:`brightness(${prefs.brightness})`}}>
            <Scene {...{flight,prefs,change,hidden,jumping}}/>
            <div className="flight-curtain" ref={curtain}/>
        </div>
        {createPortal(<aside className="flight-controls" aria-label="Управление полётом">
            {view ? <button className="flight-return" onClick={()=>setView(false)}>Вернуть интерфейс · Esc</button> : <>
                <button className="flight-toggle" aria-expanded={open} aria-label="Управление полётом" title="Управление полётом" ref={toggle} onClick={()=>setOpen(!open)}>
                    <svg viewBox="0 0 32 32" width="24" height="24" stroke="currentColor" fill="none" strokeWidth="1.6">
                        <circle cx="16" cy="16" r="9"/><ellipse cx="16" cy="16" rx="15" ry="4" transform="rotate(-32 16 16)"/>
                        <circle cx="7" cy="6" r="1.4" fill="currentColor"/>
                    </svg>
                </button>
                {open && <div ref={panel} className="flight-panel">
                    <div className="flight-head"><span>UTI / {String(sector+1).padStart(3,'0')}</span>
                        <b>{names[flight.type]}</b><button aria-label="Закрыть" onClick={()=>{setOpen(false);toggle.current.focus();}}>×</button></div>
                    <div className="flight-actions">
                        <button onClick={()=>set('pause',!prefs.pause)}>{prefs.pause ? 'Продолжить' : 'Пауза'}</button>
                        <button disabled={jumping} onClick={()=>jump()}>Гиперпрыжок</button>
                    </div>
                    <label>Качество<select value={prefs.quality} onChange={e=>set('quality',e.target.value)}>
                        <option value="auto">Автоматически</option>
                        {['Экономичное','Среднее','Высокое','Ультра'].map((q,i)=><option key={q} value={i}>{q}</option>)}
                    </select></label>
                    {ranges.map(([k,label,min,max,step])=><label key={k}>{label}
                        <input type="range" min={min} max={max} step={step} value={prefs[k]} onChange={e=>set(k,+e.target.value)}/>
                        <output>{k==='speed'?`${prefs[k]}×`:`${Math.round(prefs[k]*100)}%`}</output></label>)}
                    <div className="flight-options">
                        {Object.entries(toggles).map(([k,label])=><label key={k}>
                            <input type="checkbox" checked={prefs[k]} onChange={e=>set(k,e.target.checked)}/>{label}</label>)}
                    </div>
                    <button disabled={jumping} onClick={()=>jump(false)}>Сменить систему</button>
                    <button disabled={jumping} onClick={()=>{
                        flight.flyby=flight.traffic;
                        setPrefs({...prefs,ships:prefs.ships || 1,pause:false});
                        setOpen(false);
                        setView(true);
                    }}>Пролёт NCC-1701</button>
                    <button onClick={()=>{setOpen(false);setView(true);}}>Скрыть интерфейс</button>
                    <button className="flight-reset" onClick={()=>setPrefs(defaults)}>Сбросить настройки</button>
                </div>}
            </>}
        </aside>,document.body)}
    </>;
}

export function mount(host) {
    const root=createRoot(host);
    root.render(<Boundary><Flight/></Boundary>);
    return ()=>root.unmount();
}
