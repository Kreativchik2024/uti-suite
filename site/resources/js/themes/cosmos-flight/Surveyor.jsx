import { useEffect, useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import * as T from 'three';
import { useMaps } from './worlds';

// Local bow is -Z. Revolve a continuous deck profile so the rim stays smooth at close range.
function saucer(steps) {
    const profile=[[0,-.17],[.24,-.17],[.39,-.115],[1.16,-.052],[1.24,-.037],
        [1.25,-.024],[1.25,.024],[1.24,.037],[1.18,.05],[.45,.135],[.32,.15],[0,.15]];
    const geo=new T.LatheGeometry(profile.map(([r,y])=>new T.Vector2(r,y)),steps);
    const {position,uv}=geo.attributes;
    for(let i=0;i<position.count;i++){
        uv.setXY(i,.5-position.getX(i)/2.52,.5+position.getZ(i)/2.52);
    }
    return geo;
}

function frame(dockyard,low) {
    const {add,box,tube,ring,finish}=dockyard();
    const pearl='#e5e6df', graphite='#253240', titanium='#85909b', copper='#a34c29';
    const halfPi=Math.PI/2;
    const deck=(top,bottom,h,y,z,c)=>add(new T.CylinderGeometry(top,bottom,h,low?32:80),c,0,y,z);
    deck(.305,.4,.075,.17,-.87,pearl);
    deck(.256,.29,.03,.219,-.87,graphite);
    deck(.18,.26,.07,.269,-.87,pearl);
    deck(.113,.14,.026,.316,-.87,titanium);
    add(new T.SphereGeometry(.1,24,12).scale(1,.46,1),pearl,0,.33,-.87);
    deck(.24,.18,.068,-.177,-1.08,titanium);
    deck(.17,.135,.033,-.226,-1.08,pearl);
    deck(1.253,1.253,.038,0,-1.08,graphite);
    // Narrow swept connecting neck, lower pressure hull and inset bronze collector.
    box(.155,.65,.42,pearl,0,-.34,-.42,-.49);
    tube(.28,.225,1.37,pearl,0,-.64,.21);
    tube(.225,.135,.94,titanium,0,-.64,1.365);
    tube(.242,.28,.14,titanium,0,-.64,-.545);
    tube(.214,.215,.024,graphite,0,-.64,-.622);
    ring(.198,.013,copper,0,-.64,-.638);
    add(new T.SphereGeometry(.155,32,14).scale(1,1,.28),copper,0,-.64,-.637);
    tube(.022,.035,.15,titanium,0,-.64,-.72);
    ring(.119,.012,graphite,0,-.64,1.837);
    for(const s of [-1,1]){
        const x=s*.975;
        box(.092,1.54,.268,pearl,x*.5,-.05,1.19,.25,0,-s*.7);
        tube(.147,.115,2.24,pearl,x,.53,1.44);
        tube(.124,.149,.103,graphite,x,.53,.27);
        ring(.135,.013,titanium,x,.53,.23);
        add(new T.SphereGeometry(.12,32,16).scale(1,1,.69),'#7a2816',x,.53,.228);
        ring(.094,.006,'#e56429',x,.53,.174,true);
        ring(.057,.009,titanium,x,.53,.15);
        tube(.043,.047,.015,'#fb842b',x,.53,.14,true);
        tube(.112,.085,.13,titanium,x,.53,2.62);
        ring(.076,.012,graphite,x,.53,2.69);
        tube(.058,.058,.018,'#4e9fc1',x,.53,2.697,true);
        box(.032,.086,1.39,graphite,x+s*.12,.53,1.54,0,-s*.014);
        box(.014,.025,1.19,'#b63c18',x+s*.139,.53,1.54,0,-s*.014,0,true);
        box(.025,.028,.05,s>0?'#29edb8':'#ff3121',s*1.25,0,-1.08,0,0,0,true);
        if(low) continue;
        for(let i=0;i<7;i++) ring(.146-i*.005,.004,titanium,x,.53,.36+i*.337);
        for(let i=0;i<15;i++){
            box(.013,.014,.026,i%5?'#dcaf87':graphite,s*(.279-i*.0035),-.64,
                -.42+i*.087,0,0,0,i%5!==0);
        }
        for(let i=0;i<6;i++) box(.012,.012,.16,graphite,s*.078,-.2-i*.049,-.49+i*.026);
    }
    if(!low){
        const hoop=(r,y,c)=>add(new T.TorusGeometry(r,.004,4,144),c,0,y,-1.08,halfPi);
        hoop(1.25,.022,pearl);
        hoop(1.25,-.022,pearl);
        for(let i=0;i<168;i++){
            if(i%7===0 || i%11===0) continue;
            const a=i*Math.PI/84;
            box(.014,.011,.006,i%4?'#e7bc8f':'#8baabc',1.254*Math.sin(a),0,
                -1.08+1.254*Math.cos(a),0,a,0,true);
        }
    }
    return finish();
}

export default function Surveyor({flight,level,dockyard,focus}) {
    const ship=useRef();
    const low=level<2;
    const maps=useMaps(['deck','hull',!low && 'hull-normal']);
    const [skin,lights]=useMemo(()=>frame(dockyard,low),[dockyard,low]);
    const plate=useMemo(()=>saucer(low?72:160),[low]);
    useEffect(()=>()=>{skin.dispose(); lights.dispose(); plate.dispose();},[skin,lights,plate]);
    useFrame(({camera})=>{
        const t=(flight.traffic-flight.flyby+32)%76-32;
        const g=ship.current;
        const aspect=Math.min(1,camera.aspect/1.35);
        const depth=24-t*.61;
        g.position.set((-2.5-t*1.09)*aspect,-2.1+.85*Math.sin(t*.12),-depth)
            .applyQuaternion(camera.quaternion);
        g.position.x+=camera.position.x;
        g.position.y+=camera.position.y;
        focus.position.copy(g.position);
        g.rotation.set(.37+.14*Math.sin(t*.094),2.13+.16*Math.sin(.11*t),-.12+.08*Math.sin(t*.13));
        g.quaternion.premultiply(camera.quaternion);
        g.scale.setScalar(3.55*aspect*T.MathUtils.smoothstep(t,-32,-21));
        g.visible=t<33 && Boolean(maps?.deck.image);
    },-1);
    return <group ref={ship}>
        {maps && <>
            <mesh geometry={plate} position-z={-1.08} castShadow receiveShadow>
                <meshStandardMaterial map={maps.deck} roughness={.49} metalness={.22}/>
            </mesh>
            <mesh geometry={skin} castShadow receiveShadow>
                <meshStandardMaterial vertexColors map={maps.hull} normalMap={maps['hull-normal'] ?? null}
                    normalScale={[.24,.24]} metalness={.24} roughness={.43}/>
            </mesh>
            <mesh geometry={lights}><meshBasicMaterial vertexColors color={[1.45,1.45,1.45]} toneMapped={false}/></mesh>
        </>}
    </group>;
}
