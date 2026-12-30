import { useEffect, useMemo, useRef, useState } from 'react';
import { useFrame } from '@react-three/fiber';
import { Detailed } from '@react-three/drei';
import * as T from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { ImprovedNoise } from 'three/addons/math/ImprovedNoise.js';
import { random, useMaps } from './worlds';
import Surveyor from './Surveyor';

// Batch the hull plating and all illuminated details separately, irrespective of part count.
function dockyard() {
    const parts = [[],[]];
    function add(source, color, x,y,z, rx=0,ry=0,rz=0,lit=false) {
        const geo=source.index ? source.toNonIndexed() : source;
        geo.rotateX(rx).rotateY(ry).rotateZ(rz).translate(x,y,z);
        const {position,normal,uv}=geo.attributes;
        const count=position.count;
        // Project the same scale of plating onto long spars and short hull sections.
        if(!lit) for(let i=0;i<count;i++){
            const x=Math.abs(normal.getX(i)), y=Math.abs(normal.getY(i)), z=Math.abs(normal.getZ(i));
            const u=x>z ? position.getZ(i) : position.getX(i);
            const v=y>Math.max(x,z) ? (x>z ? position.getX(i) : position.getZ(i)) : position.getY(i);
            uv.setXY(i,u*.74,v*.74);
        }
        const rgb=new Float32Array(count*3);
        const c=new T.Color(color);
        for(let i=0;i<count;i++) c.toArray(rgb,i*3);
        geo.setAttribute('color',new T.BufferAttribute(rgb,3));
        parts[+lit].push(geo);
    }
    return {
        add,
        box:(w,h,l,...args)=>add(new T.BoxGeometry(w,h,l),...args),
        tube:(a,b,l,color,x,y,z,lit)=>add(new T.CylinderGeometry(a,b,l,20),color,x,y,z,-Math.PI/2,0,0,lit),
        ring:(r,w,c,x,y,z,lit)=>add(new T.TorusGeometry(r,w,8,r>.7 ? 96 : 32),c,x,y,z,0,0,0,lit),
        finish:()=>parts.map(set=>mergeGeometries(set)),
    };
}
const alloy='#afbdd0', steel='#384559', amber='#db7733', cyan='#65eaff';
const beams=[.28,.49,.37,.45,.32,.22,.64];
const lengths=[2.6,4.6,3.7,5,2,1.3,5.6];

function transport(type,low) {
    const {add,box,ring,tube,finish}=dockyard();
    const w=beams[type], l=lengths[type], ivory='#e1e4df';
    const cargo=type===1, laboratory=type===2;
    tube(w*.65,w*.82,l,steel,0,0,0);
    if(cargo){
        tube(.46,.51,1.36,alloy,0,0,-1.84);
        tube(.34,.46,.39,'#8997a4',0,0,-2.712);
        ring(.32,.021,steel,0,0,-2.91);
        for(let i=0;i<5;i++){
            const z=-.87+i*.54;
            box(1.09,.75,.49,i%3 ? '#b54f1d' : alloy,0,-.11,z);
            box(1.13,.77,.038,steel,0,-.11,z-.21);
            if(!low) for(let j=0;j<5;j++) box(1.1,.68,.019,'#633b2a',0,-.11,z-.14+.072*j);
        }
        box(.56,.2,3.08,ivory,0,.37,.09);
    } else if(laboratory){
        tube(.309,.39,.87,ivory,0,0,-1.56);
        ring(1.05,.105,ivory,0,0,-.38);
        ring(1.05,.073,steel,0,0,-.225);
        for(let i=0;i<24;i++){
            const a=Math.PI*i/12,x=Math.cos(a),y=Math.sin(a);
            if(i%4===0) box(.84,.045,.089,alloy,.62*x,.62*y,-.36,0,0,a);
            if(low) continue;
            box(.205,.21,.23,i%6?alloy:amber,1.05*x,1.05*y,-.354,0,0,a);
            box(.018,.138,.016,'#b4d7fb',1.155*x,1.155*y,-.35,0,0,a,true);
        }
    } else {
        for(const [y,width,height,length,color] of [
            [0,.83,.4,2.96,ivory],[.19,.8,.345,2.81,'#14283d'],[.42,.59,.22,2.54,ivory],
        ]) add(new T.SphereGeometry(1,48,20).scale(width,height,length),color,0,y,0);
        for(const s of [-1,1]) for(let i=0;i<34;i++){
            const z=(i-16.5)*.136;
            const x=.8*Math.sqrt(1-(z/2.81)**2-((.31-.19)/.345)**2);
            box(.06,.046,.086,i%7?'#dfa268':'#804526',s*x,.31,z,0,0,0,true);
        }
    }
    for(const s of [-1,1]){
        const x=s*w*1.65;
        box(w*1.65,.12,.48,alloy,x*.5,0,.35*l);
        tube(w*.29,w*.48,l*.32,ivory,x,0,l*.36);
        tube(w*.48,w*.42,.14,steel,x,0,l*.52+.06);
        tube(w*.31,w*.31,.018,cyan,x,0,l*.52+.134,true);
        if(!low){
            ring(w*.38,.014,alloy,x,0,l*.52+.134);
            for(let i=0;i<4;i++) ring(w*(.37+i*.032),.019,steel,x,0,l*(.33+.053*i));
        }
    }
    return finish();
}

// scout, container ship, lab, passenger vessel, tug, drone, carrier
function vessel(type, low=false) {
    if(type>=1 && type<=3) return transport(type,low);
    const {add,box,tube,ring,finish}=dockyard();
    const w=beams[type], l=lengths[type];
    tube(w*.56,w,l,steel,0,0,0);
    tube(w*.38,w*.61,l*.19,alloy,0,0,-.59*l);
    tube(w*.36,w*.4,.045,steel,0,0,-.69*l);
    box(w*1.08,w*.42,l*.28,alloy,0,w*.6,-.24*l);
    const canopy=new T.SphereGeometry(1,20,10).scale(.55*w,.39*w,.14*l);
    add(canopy,'#183955',0,w*.79,-.245*l);
    for (const s of [-1,1]) {
        box(w*1.65,w*.24,l*.4,alloy,s*w*.98,0,l*.13,0,-s*.38,s*.13);
        tube(w*.26,w*.45,l*.71,alloy,s*w*1.65,0,l*.16);
        tube(w*.17,w*.27,l*.18,steel,s*w*1.65,0,-l*.28);
        const engineX=s*w*1.65, exhaust=l*.52+.12;
        tube(w*.47,w*.41,.24,steel,engineX,0,l*.52);
        tube(w*.32,w*.31,.018,cyan,engineX,0,exhaust,true);
        if (low) continue;
        for(let i=0;i<5;i++){
            const z=l*(.012+i*.047);
            ring(w*.39,.012,i===1 ? amber : steel,engineX,0,z);
            box(.028,.028,l*.04,'#b49d75',engineX+s*w*.365,w*.08,z);
        }
        ring(w*.375,w*.059,alloy,engineX,0,exhaust);
        ring(w*.258,w*.024,'#004bb8',engineX,0,exhaust+.014,true);
        tube(w*.14,w*.14,.028,'#e1ffff',engineX,0,exhaust+.004,true);
        for(let i=0;i<12;i++){
            const a=Math.PI*i/6;
            box(w*.045,w*.145,.206,i%4 ? '#666d78' : amber,engineX+w*.443*Math.cos(a),
                w*.443*Math.sin(a),exhaust-.105,0,0,a);
        }
        for(let i=0;i<6;i++) {
            const z=l*(i*.033-.342);
            box(.014,.019,l*.023,cyan,s*w*.542,w*.76,z,0,0,0,true);
            box(.012,.042,l*.026,'#09223d',s*w*.538,w*.76,z);
        }
        // Bay doors along the keel, with an inset amber guide strip.
        box(w*.2,w*.32,l*.63,'#192335',s*w*.69,-.45*w,.02*l);
        for(let i=0;i<7;i++){
            box(w*.215,w*.29,l*.077,i===5 ? amber : '#8796aa',s*w*.71,-.46*w,l*(i*.09-.25));
        }
        // Swept lifting bodies with bevels, raised equipment bays and separated heat shields.
        const wing=new T.Shape();
        const span=(type===0 ? 3.8 : 2.45)*w;
        wing.moveTo(0,-l*.34);
        wing.lineTo(s*span,l*.19);
        wing.lineTo(s*span*.95,l*.34);
        wing.lineTo(s*.4*w,l*.22);
        wing.closePath();
        add(new T.ExtrudeGeometry(wing,{depth:.07,bevelSegments:1,bevelSize:.034,bevelThickness:.022}),
            steel,0,0,0,Math.PI/2);
        box(w*.72,.064,l*.33,alloy,s*w*.77,w*.56,l*.22,0,-s*.13,s*.31);
        box(.05,.35,l*.18,steel,s*w*1.65,w*.49,l*.32,-.4,0,-s*.49);
        box(.06,.054,l*.15,amber,s*w*1.84,w*.86,l*.38,-.4,0,-s*.49);
        for(let i=0;i<8;i++){
            box(w*.68,.03,l*.03,i===0 ? amber : steel,s*w*.75,w*.68,i*l*.039,0,0,s*.27);
            box(.027,.032,.024,cyan,s*w*2.07,0,l*(.28+i*.023),0,0,0,true);
        }
        for(let i=0;i<13;i++){
            const z=l*(i/15-.415);
            box(w*.24,w*.62,l*.057,i%5 ? alloy : steel,s*w*.78,0,z);
            box(.027,.035,l*.036,i%4 ? cyan : '#fff3cb',s*w*.928,.062,z,0,0,0,true);
            if(type===6) box(.025,.025,l*.042,'#ffd7a3',s*w*.93,-.06,z,0,0,0,true);
        }
        for(let i=0;i<5;i++){
            tube(w*.43,w*.43,.06,i===1 ? amber : steel,s*w*1.65,0,l*(.28+i*.044));
        }
        if(type===4 || type===5) box(.07,.08,1.15,amber,s*w*1.65,0,-.71);
        if(type===6) box(.51,.28,4.2,steel,s*1.32,-.09,.24);
        box(.05,.06,.09,s>0 ? '#48ffbe' : '#ff4b3b',s*w*2.08,0,l*.29,0,0,0,true);
    }
    if(!low) {
        for(let i=0;i<3;i++){
            const z=i*.104;
            box(.034,.49+i*.078,.044,steel,.08,w*.96,z);
            box(.04,.04,.05,'#ff4533',.08,w*.96+.245+i*.039,z,0,0,0,true);
        }
        tube(w*.59,w*.55,.08,'#141e2e',0,0,l*.5+.03);
        ring(w*.5,.028,'#a1aabe',0,0,l*.5+.074);
        ring(w*.37,.009,cyan,0,0,l*.5+.076,true);
        for(let j=0;j<7;j++) box(w*.9,.1,l*.048,j===4 ? amber : alloy,0,w*.86,l*(j*.06+.04));
    }
    return finish();
}

function station(type) {
    const {box,ring,tube,finish}=dockyard();
    tube(.16,.29,2.1,alloy,0,0,0);
    for(let i=0;i<8;i++) tube(.3,.3,.052,steel,0,0,i*.22-.72);
    ring(.14,.02,cyan,0,0,-1.06,true);
    for (const s of [-1,1]) {
        tube(.18,.21,.23,steel,0,0,s*1.1);
        ring(.17,.019,alloy,0,0,s*1.216);
        ring(.135,.009,cyan,0,0,s*1.222,true);
    }
    if(type!==1){
        ring(1.48,.085,alloy,0,0,0);
        ring(1.42,.022,cyan,0,0,-.063,true);
        ring(1.57,.042,steel,0,0,.06);
        if(type===2) ring(1.18,.11,steel,0,0,.61);
    }
    for(let i=0;i<32;i++){
        const a=i*Math.PI/16, x=Math.cos(a), y=Math.sin(a);
        if(type!==1){
            box(.24,.23,.26,i%4 ? steel : amber,x*1.48,y*1.48,0,0,0,a);
            for(const s of [-1,1]){
                box(.15,.16,.036,alloy,x*1.48,y*1.48,s*.144,0,0,a);
                for(let j=-1;j<=1;j++){
                    box(.024,.125,.01,j===0 ? cyan : '#ffd291',
                        x*(1.48+j*.046),y*(1.48+j*.046),s*.166,0,0,a,true);
                }
            }
            if(i%4===0){
                box(1.34,.039,.037,steel,x*.82,y*.82,.23,0,0,a);
                box(1.34,.039,.037,alloy,x*.82,y*.82,0,0,0,a);
                for(let j=0;j<6;j++){
                    const r=.32+j*.20;
                    box(.305,.022,.021,j%2 ? alloy : steel,x*r,y*r,.115,0,j%2 ? .855 : -.855,a);
                }
                tube(.071,.058,.61,alloy,1.48*x,1.48*y,.14);
                ring(.056,.013,amber,x*1.48,y*1.48,.453);
            }
        }
        if(i%8===0){
            box(1.44,.075,.09,alloy,x*.76,y*.76,0,0,0,a);
            if(type===1 || type===3) for(let j=0;j<9;j++){
                const r=.58+j*.16;
                box(.158,.6,.032,alloy,x*r,y*r,.09,0,0,a);
                for(const s of [-1,1]){
                    box(.14,.275,.04,j%3 ? '#183466' : '#25457c',x*r-s*y*.147,y*r+s*x*.147,.09,0,0,a);
                }
            }
            if(type>=2) tube(.11,.18,.81,alloy,x*1.48,y*1.48,.35);
        }
    }
    return finish();
}

function Hull({type, port=false, low=false}) {
    const maps=useMaps(low ? [] : ['hull','hull-normal']);
    const [skin,lights]=useMemo(()=>port ? station(type) : vessel(type,low),[type,port,low]);
    useEffect(()=>()=>{skin.dispose(); lights.dispose();},[skin,lights]);
    if(!low && !maps) return null;
    return <>
        <mesh geometry={skin}>
            <meshStandardMaterial vertexColors map={maps?.hull ?? null} normalMap={maps?.['hull-normal'] ?? null}
                normalScale={[.46,.46]} roughness={.39} metalness={.32} onBeforeCompile={metalRim}/>
        </mesh>
        <mesh geometry={lights}><meshBasicMaterial vertexColors color={[3,3,3]} toneMapped={false}/></mesh>
    </>;
}

function metalRim(shader) {
    shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',`
        float fresnel=pow(1.-clamp(dot(normal,normalize(vViewPosition)),0.,1.),3.);
        vec3 reflected=reflect(-normalize(vViewPosition),normal);
        float glint=pow(max(0.,dot(reflected,mat3(viewMatrix)*normalize(vec3(-.8,.4,.3)))),36.);
        outgoingLight+=vec3(.09,.17,.29)*fresnel+vec3(1.,.86,.68)*glint*(.12+fresnel);
        outgoingLight+=diffuseColor.rgb*vec3(.025,.05,.083);
        #include <opaque_fragment>`);
}

function Ship({flight,index}) {
    const group=useRef();
    const offset=index*17+15;
    const [leg,setLeg]=useState(()=>Math.floor((flight.traffic+offset)/88));
    const thrust=useMemo(()=>({time:{value:0}}),[]);
    const type=(leg*3+index+2)%7;
    const beam=beams[type], length=lengths[type];
    useFrame(()=>{
        const g=group.current;
        const u=(flight.traffic+offset)%88;
        thrust.time.value=flight.time+index;
        const side=index%2 ? 1 : -1;
        const cycle=Math.floor((flight.traffic+offset)/88);
        if(cycle!==leg) setLeg(cycle);
        const mode=(index+leg)%5;
        const approach=mode===0;
        const size=type===6 ? 3.2 : type===3 ? 1.8 : type===2 ? 1.45 : 1;
        const z=approach ? u*3.1-88 : mode===1 ? 28-u*1.8 : -48+12*Math.sin(u*.075);
        const x=mode===2 ? u*2.5-110 : side*(mode===3 ? 12 : 9+size*2)+Math.sin(u*.08)*3;
        g.position.set(x, (index%3-1)*6+Math.cos(u*.1)*2+(type===6?12:0),z);
        g.rotation.set(.19*Math.cos(u*.14),approach ? Math.PI-.16 : mode===2 ? -1.54 : .36*side,.29*Math.sin(u*.12));
        g.scale.setScalar(size*T.MathUtils.smoothstep(Math.min(u,88-u),0,6));
    });
    return <group ref={group}>
        <Detailed distances={[0,65]} hysteresis={.1}>
            <group><Hull type={type}/></group><group><Hull type={type} low/></group>
        </Detailed>
        {type===6 && [-1,1].map(s=><group key={s} position={[s*2.7,.3,1.3]} scale={.37}>
            <Hull type={0} low/>
        </group>)}
        {[-1,1].map(s=><group key={s} position={[s*beam*1.65,0,length*.52+.14]}>
            <mesh position-z={length*.16} rotation-x={Math.PI/2}>
                <cylinderGeometry args={[.018,beam*.31,length*.32,18,1,true]}/>
                <shaderMaterial uniforms={thrust} transparent depthWrite={false} blending={T.AdditiveBlending}
                    vertexShader={`varying vec2 jet; void main(){
                        jet=uv;
                        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
                    }`}
                    fragmentShader={`varying vec2 jet; uniform float time;
                    void main(){
                        float pulse=.9+.1*sin(time*9.-jet.y*28.);
                        float intensity=pow(clamp(1.-jet.y,0.,1.),2.3)*pulse;
                        gl_FragColor=vec4(mix(vec3(.03,.24,1.),vec3(.39,1.,1.),intensity),intensity);
                    }`}/>
            </mesh>
            <mesh>
                <planeGeometry args={[beam*2.7,beam*2.7]}/>
                <shaderMaterial transparent blending={T.AdditiveBlending} depthWrite={false}
                    vertexShader={`varying vec2 v; void main(){
                        v=uv-.5;
                        vec4 p=modelViewMatrix*vec4(0.,0.,0.,1.);
                        p.xy+=position.xy*length(modelViewMatrix[0].xyz);
                        gl_Position=projectionMatrix*p;
                    }`}
                    fragmentShader={`varying vec2 v; void main(){
                        gl_FragColor=vec4(.13,.64,1.,.52*exp(-dot(v,v)*33.));
                    }`}/>
            </mesh>
        </group>)}
    </group>;
}

export function Traffic({flight,prefs,level,focus}) {
    const port=useRef(), shuttle=useRef();
    useFrame(()=>{
        const t=flight.time, phase=flight.phase;
        const g=port.current;
        g.position.set(13*flight.side,6*Math.sin(t*.04),phase*2.6-188);
        g.rotation.set(.25,.38,t*.065);
        g.scale.setScalar(4.5*T.MathUtils.smoothstep(phase,0,12));
        shuttle.current.position.set(.9,0,2.4+1.6*Math.cos(t*.32));
    });
    return <>
        <group ref={port}>
            <Hull type={flight.sector%4} port/>
            <group ref={shuttle} scale={prefs.ships ? .1 : 0}><Hull type={5}/></group>
        </group>
        {prefs.ships>0 && <Surveyor flight={flight} level={level} dockyard={dockyard} focus={focus}/>}
        {Array.from({length:Math.ceil(2*prefs.ships)},(_,i)=><Ship key={i} index={i} flight={flight}/>)}
    </>;
}

export function OrbitalPort({flight,ships}) {
    const orbit=useRef();
    useFrame(()=>{ orbit.current.rotation.y=flight.time*.043; });
    return <group ref={orbit} rotation-z={.26}>
        <group scale={.07} position={[0,0,1.23]}><Hull port type={1}/></group>
        {ships>0 && <group scale={.018} rotation-y={-Math.PI/2} position={[-.23,0,1.22]}>
            <Hull type={1}/>
        </group>}
        <group scale={.044} position={[0,0,-1.23]}><Hull port type={2}/></group>
    </group>;
}

function stoneGeometry(detail,seed) {
    const geo=new T.IcosahedronGeometry(1,detail);
    const p=geo.attributes.position;
    const rand=random(28431+seed*2707);
    const noise=new ImprovedNoise();
    const family=seed%4;
    const pits=Array.from({length:detail>8 ? 24 : 5},()=>{
        const v=new T.Vector3(rand()-.5,rand()-.5,rand()-.5).normalize();
        return {v,r:.065+rand()**2*.23};
    });
    if(family===0) pits.push({v:new T.Vector3(.18,.24,.95).normalize(),r:.59});
    const planes=Array.from({length:12},()=>({
        n:new T.Vector3(rand()-.5,rand()-.5,rand()-.5).normalize(), d:.57+.38*rand(),
    }));
    const tones=new Float32Array(p.count*3);
    const point=new T.Vector3();
    const vertices=new Map(), keys=[];
    for(let i=0;i<p.count;i++){
        point.fromBufferAttribute(p,i);
        const {x,y,z}=point;
        // A non-indexed icosphere has six copies of most points, including UV seams.
        const key=Math.round(x*1000)*1e8+Math.round(y*1000)*1e4+Math.round(z*1000);
        const existing=vertices.get(key);
        if(existing){
            p.copyAt(i,p,existing.index);
            tones.fill(tones[existing.index*3],i*3,i*3+3);
            keys.push(existing);
            continue;
        }
        const vertex={index:i,normal:new T.Vector3()};
        vertices.set(key,vertex);
        keys.push(vertex);
        let radius=1;
        for(const {n,d} of planes) radius=Math.min(radius,d/Math.max(.01,point.dot(n)));
        const mass=noise.noise(x*1.6+seed*3,y*1.6,z*1.6);
        const strata=noise.noise(x*4.8+seed,y*5,z*4.8);
        const grit=noise.noise(x*14,y*13+seed,z*12);
        const fault=Math.abs(x-.42*y+.23*mass+.08*strata-.14);
        const split=Math.exp(-fault*24);
        radius+=.15*mass+.055*strata+.023*grit-.093*split;
        if(family===2) radius*=1-.35*Math.exp(-((x+.05+mass*.15)**2)*14);
        let tone=.94-split*.68+strata*.23+grit*.17;
        for(const {v,r} of pits){
            const d=point.distanceTo(v)/r;
            if (d>=1.35) continue;
            const floor=Math.max(0,1-d*d);
            const lip=Math.exp(-((d-1)**2)*69);
            radius+=r*(lip*.085-floor*.43);
            tone+=lip*.16-floor*.62;
        }
        tones.fill(Math.max(.09,tone),i*3,i*3+3);
        p.setXYZ(i,(x+.12*y)*radius*(family===2?1.48:1),y*radius*(family===1?.62:.91),z*radius*(family===1?1.38:1));
    }
    geo.setAttribute('color',new T.BufferAttribute(tones,3));
    geo.computeVertexNormals();
    // Blend adjacent facets across UV seams while retaining chipped edges.
    const normals=geo.attributes.normal;
    for(let i=0;i<p.count;i++) keys[i].normal.add(point.fromBufferAttribute(normals,i));
    for(const v of vertices.values()) v.normal.normalize();
    for(let i=0;i<p.count;i++){
        point.fromBufferAttribute(normals,i).lerp(keys[i].normal,.47).normalize();
        normals.setXYZ(i,point.x,point.y,point.z);
    }
    return geo;
}

// Sample the scan in local space so it stays attached to tumbling rocks and
// keeps its scale across steep crater walls, without seams at spherical poles.
function regolith(shader) {
    const varyings='varying vec3 rockPosition, rockNormal;\n';
    shader.vertexShader=varyings+shader.vertexShader.replace('#include <begin_vertex>',`
        #include <begin_vertex>
        rockPosition=position;
        rockNormal=normal;
    `);
    shader.fragmentShader=varyings+shader.fragmentShader.replace('#include <map_fragment>',`
        vec3 weights=pow(abs(normalize(rockNormal)),vec3(4.));
        weights/=max(dot(weights,vec3(1.)),.0001);
        vec3 pRock=rockPosition*.64+.5;
        vec3 rockColor=texture2D(map,pRock.yz).rgb*weights.x
            +texture2D(map,pRock.zx).rgb*weights.y+texture2D(map,pRock.xy).rgb*weights.z;
        diffuseColor.rgb*=max(vec3(.06),rockColor*1.19-.11);
    `).replace('#include <normal_fragment_maps>',`
        vec2 a=texture2D(normalMap,pRock.yz).xy*2.-1.;
        vec2 b=texture2D(normalMap,pRock.zx).xy*2.-1.;
        vec2 c=texture2D(normalMap,pRock.xy).xy*2.-1.;
        vec3 slope=vec3(0.,a)*weights.x+vec3(b.y,0.,b.x)*weights.y+vec3(c,0.)*weights.z;
        vec3 dx=dFdx(-vViewPosition), dy=dFdy(-vViewPosition);
        vec3 tangent=cross(dy,normal), bitangent=cross(normal,dx);
        float det=dot(dx,tangent);
        vec3 perturb=tangent*dot(slope,dFdx(rockPosition))+bitangent*dot(slope,dFdy(rockPosition));
        normal=normalize(normal+2.1*perturb*sign(det)/max(abs(det),1.e-9));
    `);
}

function Rocks({flight, detail, count, seed}) {
    const mesh=useRef();
    const near=seed<4;
    const maps=useMaps(near ? ['bennu','bennu-normal'] : ['stone','stone-normal']);
    const geometry=useMemo(()=>stoneGeometry(detail,seed),[detail,seed]);
    useEffect(()=>()=>geometry.dispose(),[geometry]);
    const dummy=useMemo(()=>new T.Object3D(),[]);
    const pool=useMemo(()=>{
        const rand=random(613+seed*3571);
        const shades=['#aeaaa4','#908983','#9ea2a8','#987763','#c6bfb1'];
        return Array.from({length:count},(_,i)=>{
            const size=near ? 1.3+rand()*2 : .13+2.3*rand()**2.5;
            const angle=rand()*Math.PI*2+(near?seed*1.73+i*2.4:0);
            const r=near ? 6.5+size*1.85+rand()*5 : 17+rand()*86;
            return {x:r*Math.cos(angle),y:r*Math.sin(angle)*.76, size, angle,color:new T.Color(shades[(seed+i)%shades.length]),
                depth:near ? (seed*17+i*74+22+rand()*7)%296 : rand()*296,
                width:.74+.42*rand(),height:.71+.46*rand(),
                spin:(rand()-.5)*.24/Math.sqrt(size),tilt:rand()*Math.PI+seed*.71};
        });
    },[count,seed,near]);
    useFrame(()=>{
        let visible=0;
        for(let i=0;i<count;i++){
            const {angle,depth,size,width,height,x,y,spin,tilt}=pool[i];
            const z=8-T.MathUtils.euclideanModulo(depth-flight.distance,296);
            if(z>size*1.65 || (near && z< -138)) continue;
            dummy.position.set(x,y,z);
            dummy.rotation.set(tilt,angle+flight.time*spin,angle*.64,'ZXY');
            const scale=size*(near ? T.MathUtils.smoothstep(z,-138,-104) : T.MathUtils.smoothstep(z,-288,-228));
            dummy.scale.set(width*scale,height*scale,scale);
            dummy.updateMatrix();
            mesh.current.setColorAt(visible,pool[i].color);
            mesh.current.setMatrixAt(visible++,dummy.matrix);
        }
        mesh.current.count=visible;
        if(visible) mesh.current.instanceColor.needsUpdate=true;
        mesh.current.instanceMatrix.needsUpdate=true;
    });
    return <instancedMesh ref={mesh} args={[geometry,undefined,count]} frustumCulled={false}>
        {maps && <meshStandardMaterial vertexColors roughness={.98} map={maps[near?'bennu':'stone']}
            normalMap={maps[near?'bennu-normal':'stone-normal']} normalScale={[.86,.86]}
            {...(near ? {onBeforeCompile:regolith} : {})}/>}
    </instancedMesh>;
}

export function Asteroids({flight,level}) {
    return [0,1,2,3,4,5,6,7].map(n=><Rocks key={n} seed={n} flight={flight}
        detail={n<4 ? [8,15,28,40][level] : 2+level} count={n<4 ? 4 : 12+level*9}/>);
}
