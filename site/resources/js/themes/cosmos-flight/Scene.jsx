import { useEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { Bloom, EffectComposer, FXAA } from '@react-three/postprocessing';
import * as T from 'three';
import { Planet, random, sunlight, mapsReady } from './worlds';
import Sky from './Sky';
import { Traffic, Asteroids, OrbitalPort } from './Traffic';
import Salvage from './Salvage';

const route = [0,1,3,6,9,4,2,5,8,7];
export function system(sector) {
    const rand=random((sector+1)*7919);
    const type=sector<10 ? route[sector] : (sector+Math.floor(rand()*9))%10;
    return { sector, type, side:sector===0 || rand()>.5 ? 1 : -1,
        height:sector===0 ? -7 : 28*rand()-14, length:100+rand()*43 };
}

function Encounter({flight,sector,level,prefs}) {
    const body=useRef();
    const {type,side,height}=useMemo(()=>system(sector),[sector]);
    useFrame(()=>{
        const u=flight.phase-(sector===flight.sector ? 0 : flight.length);
        const radius=type===1 ? 32 : 41;
        const offset=type===1 ? 57 : 51;
        body.current.position.set(side*offset,height,-127+2.7*u);
        body.current.scale.setScalar(radius*T.MathUtils.smoothstep(u,-49,-20));
    });
    return <group ref={body}>
        <Planet type={type} flight={flight} level={level}/>
        {type===9 && <OrbitalPort flight={flight} ships={prefs.ships}/>}
    </group>;
}

function Director({flight, prefs, change, decline, level}) {
    const pointer=useMemo(()=>new T.Vector2(),[]);
    const frames=useRef({elapsed:0,count:0});
    const world=useRef(), light=useRef();
    const focus=useMemo(()=>new T.Object3D(),[]);
    const [next,setNext]=useState(null);
    useEffect(()=>{
        function move(e) {
            pointer.set((e.clientX/innerWidth-.5)*.074,(e.clientY/innerHeight-.5)*.074);
        }
        window.addEventListener('pointermove',move);
        return ()=>window.removeEventListener('pointermove',move);
    },[pointer]);
    useFrame(({camera,gl,invalidate},dt)=>{
        if (document.hidden) return;
        const f=flight;
        if (f.restore) {
            camera.rotation.set(...f.restore);
            f.restore=null;
        }
        if (!f.ready) {
            if (f.rendered && mapsReady()) {
                f.ready=true;
                gl.domElement.closest('.flight-render')?.setAttribute('data-ready','');
            } else {
                f.rendered=mapsReady();
                if (f.rendered) invalidate();
            }
            dt=0;
        }
        const stats=frames.current;
        if (!prefs.pause && dt<1.5) {
            stats.elapsed+=dt;
            stats.count++;
            if (stats.elapsed>4) {
                if (stats.count/stats.elapsed<27 && level>0) decline(level-1);
                stats.elapsed=stats.count=0;
            }
        }
        const delta=Math.min(dt,1);
        const step=prefs.pause ? 0 : delta*prefs.speed;
        f.time+=step;
        f.traffic+=step*prefs.ships;
        f.distance+=step*2.7+delta*95*f.warp;
        f.phase+=step*prefs.planets;
        if (f.phase>=f.length) {
            if (prefs.autoJump) f.jump();
            else change(f.phase-f.length);
        }
        const u=f.phase, side=f.side;
        const upcoming=u>f.length-51 ? f.sector+1 : null;
        if (upcoming!==next) setNext(upcoming);
        const look=Math.exp(-(((u-36)/18)**2));
        const x=2.6*Math.sin(f.time*.073)+.82*Math.sin(f.time*.19);
        const y=1.7*Math.sin(f.time*.087);
        // Floating origin: rebase scenery along the flight path, never accumulate huge coordinates.
        camera.position.set(x,y,-(f.distance%1024));
        const ease=1-Math.exp(-delta*2.2);
        const mouse=prefs.parallax ? 1 : 0;
        const aim=[-pointer.y*mouse+.032*Math.sin(f.time*.054),-side*.31*look-pointer.x*mouse,.018*Math.sin(f.time*.093)];
        for(const [i,k] of ['x','y','z'].entries()) camera.rotation[k]+=(aim[i]-camera.rotation[k])*ease;
        camera.rotation.toArray(f.rotation);
        world.current.position.z=camera.position.z;
        light.current.intensity=3.45+.65*Math.sin(f.time*.051);
    },-2);
    // Follow the ship after its transform has been updated, keeping the sun direction constant.
    useFrame(()=>light.current.position.copy(focus.position).addScaledVector(sunlight,3),-.5);
    return <>
        <hemisphereLight args={['#a8c6f5','#425979',.16]}/>
        <directionalLight position={[3,-1,-5]} color="#78acff" intensity={.48}/>
        <group ref={world}>
            <primitive object={focus}/>
            <directionalLight ref={light} target={focus} color="#fff4dd" castShadow={level>=2 && prefs.ships>0}
                shadow-mapSize={[1024,1024]} shadow-camera-left={-11} shadow-camera-right={11}
                shadow-camera-top={11} shadow-camera-bottom={-11} shadow-camera-near={12} shadow-camera-far={46}
                shadow-normalBias={.022} shadow-bias={-.00035}/>
            {[flight.sector,...(next && next!==flight.sector ? [next] : [])].map(sector=>
                <Encounter key={sector} {...{flight,sector,level,prefs}}/>)}
            <Traffic flight={flight} prefs={prefs} level={level} focus={focus}/>
            {prefs.rocks && <Asteroids flight={flight} level={level}/>}
            {prefs.debris && <Salvage flight={flight} level={level}/>}
        </group>
        <Sky flight={flight} prefs={prefs} level={level}/>
    </>;
}

export default function Scene({flight,prefs,change,hidden,jumping}) {
    const [cap,decline]=useState(3);
    useEffect(()=>decline(3),[prefs.quality]);
    const quality=prefs.quality==='auto' ? (navigator.hardwareConcurrency<=4 ? 1 : 2) : +prefs.quality;
    const level=Math.min(quality,cap);
    const dpr=Math.min(devicePixelRatio,[.72,1,1.35,1.75][level]);
    return <Canvas camera={{fov:55,near:.1,far:2400}} dpr={dpr} shadows="percentage"
        gl={{antialias:false,alpha:false,preserveDrawingBuffer:true,powerPreference:'high-performance'}}
        frameloop={hidden ? 'never' : prefs.pause && !jumping ? 'demand' : 'always'}>
        <color attach="background" args={['#02040a']}/>
        <Director {...{flight,prefs,level,change,decline}}/>
        {level>=2 && <EffectComposer multisampling={0}>
            <FXAA/>
            <Bloom luminanceThreshold={.94} intensity={prefs.bloom ? .35 : 0} mipmapBlur levels={4}/>
        </EffectComposer>}
    </Canvas>;
}
