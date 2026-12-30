import { useEffect, useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import * as T from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { random } from './worlds';

// Each family shares one mesh. Painted metal, photovoltaic glass and insulation
// have different reflectance, even when seen edge-on in the same debris stream.
function wreckage(kind) {
    const parts=[];
    const rand=random(977+kind);
    const silver='#abb2b6', joint='#485360';
    function add(geo,color,x=0,y=0,z=0,angle=0) {
        geo.rotateZ(angle).translate(x,y,z);
        const rgb=new T.Color(color);
        const colors=new Float32Array(geo.attributes.position.count*3);
        for(let i=0;i<colors.length;i+=3) rgb.toArray(colors,i);
        geo.setAttribute('color',new T.BufferAttribute(colors,3));
        parts.push(geo);
    }
    const box=(w,h,d,...args)=>add(new T.BoxGeometry(w,h,d),...args);
    if(kind===0){
        // A severed array, with missing cells, a snapped rail and a loose cable.
        box(2.16,.045,.045,silver,0,-.415);
        box(1.61,.045,.045,silver,-.275,.415);
        box(.064,.84,.065,joint,-1.05);
        box(.27,.16,.15,silver,-1.2);
        for(let i=0;i<10;i++){
            const x=-.93+i*.21;
            const rows=i<7?4:i===7?3:i===8?1:2;
            box(.205,rows*.2,.016,'#778297',x,-.4+rows*.1);
            for(let j=0;j<rows;j++){
                if(i===6 && j===1) continue;
                box(.191,.181,.024,rand()>.5?'#182e57':'#24375a',x,j*.2-.3);
                box(.005,.18,.026,'#8b96ab',x,j*.2-.3);
            }
        }
        const wire=new T.CatmullRomCurve3([[.46,.41,0],[.62,.4,.06],[.88,.27,.12],[1.22,.43,.28]]
            .map(p=>new T.Vector3(...p)));
        add(new T.TubeGeometry(wire,12,.011,5), '#b07839');
    } else if(kind===1){
        // An open truss: exposed braces, sheared ends and a mounting collar.
        for(const s of [-1,1]){
            box(s>0?1.74:2.16,.06,.065,silver,s>0?-.21:0,s*.22);
            box(.09,.49,.09,joint,-.94,0,s*.04);
        }
        for(let j=0;j<5;j++) box(.55,.041,.049,j%2?silver:joint,-.78+.345*j,0,0,j%2?-.89:.89);
        box(.54,.048,.052,silver,.83,-.12,.032,.38);
        add(new T.TorusGeometry(.23,.042,6,24),'#bd9872',-1.11,0,0);
    } else if(kind===2){
        // Thin launch-stage skin with a jagged tear along its open edge.
        const shell=new T.CylinderGeometry(.63,.69,1.58,20,6,true,-1.25,2.38);
        const p=shell.attributes.position;
        for(let i=0;i<p.count;i++){
            if(p.getY(i)>.7) p.setY(i,p.getY(i)-rand()*.45);
            p.setZ(i,p.getZ(i)-.43+.036*rand());
        }
        shell.computeVertexNormals();
        add(shell,'#c9c8bf');
        for(const y of [-.72,-.61,.16]){
            add(new T.CylinderGeometry(.69,.69,.048,20,1,true,-1.25,2.38),
                y>0?'#ab5326':joint,0,y,-.43);
        }
    } else {
        const foil=new T.PlaneGeometry(1.32,.93,9,7);
        const p=foil.attributes.position;
        for(let i=0;i<p.count;i++){
            const x=p.getX(i),y=p.getY(i);
            p.setXYZ(i,x+.095*rand(),y+.12*rand(),.43*Math.abs(x+y*.41)+.14*rand());
        }
        foil.computeVertexNormals();
        add(foil,'#d7a259');
    }
    return mergeGeometries(parts);
}

function Fragments({kind,flight,count}) {
    const ref=useRef();
    const geometry=useMemo(()=>wreckage(kind),[kind]);
    useEffect(()=>()=>geometry.dispose(),[geometry]);
    const body=useMemo(()=>new T.Object3D(),[]);
    const fragments=useMemo(()=>{
        const rand=random(1986+kind*7919);
        return Array.from({length:count},(_,i)=>{
            const cloud=kind===3?Math.floor(i/6):i;
            const side=cloud%2?1:-1;
            const anchor=kind===0 && i===0;
            return {
                x:anchor?-12:side*(8+10*rand()+kind*1.6),
                y:anchor?3.5:(cloud%3-1)*6+rand()*9-4,
                depth:anchor?26:26+cloud*58+rand()*24,
                size:anchor?1.47:kind===3?.07+.29*rand():.52+.72*rand(),
                spin:(rand()-.5)*(kind===3?1.9:.54),
                roll:anchor?-.48:rand()*Math.PI,
                pitch:anchor?.29:rand()*Math.PI,
            };
        });
    },[kind,count]);
    useFrame(()=>{
        let visible=0;
        for(const f of fragments){
            const z=5-T.MathUtils.euclideanModulo(f.depth-flight.distance,290);
            if(z>2 || z< -128) continue;
            body.position.set(f.x+1.6*Math.sin(f.roll+flight.time*.027),f.y,z);
            body.rotation.set(f.pitch,f.spin*flight.time-f.roll*.65,f.roll,'ZXY');
            body.scale.setScalar(f.size*T.MathUtils.smoothstep(z,-128,-94));
            body.updateMatrix();
            ref.current.setMatrixAt(visible++,body.matrix);
        }
        ref.current.count=visible;
        ref.current.instanceMatrix.needsUpdate=true;
    });
    return <instancedMesh ref={ref} args={[geometry,undefined,count]} frustumCulled={false}>
        <meshStandardMaterial vertexColors metalness={kind===3?.66:.34} roughness={[.28,.49,.44,.32][kind]}
            side={kind>=2?T.DoubleSide:T.FrontSide}/>
    </instancedMesh>;
}

export default function Salvage({flight,level}) {
    return [0,1,2,3].map(kind=><Fragments key={kind} kind={kind} flight={flight}
        count={kind===3?12+level*6:5}/>);
}
