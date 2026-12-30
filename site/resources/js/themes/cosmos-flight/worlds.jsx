import { useEffect, useMemo, useRef, useState } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as T from 'three';

// Albedo, packed height/roughness/emission, atmospheric colour, surface tint, clouds.
const worlds = [
    ['earth', 'relief', '#429cff', '#ffffff', .85],
    ['saturn', null, '#ffc999', '#fff4df', 0],
    ['ice', 'ice-data', '#45fff5', '#ccffff', .16],
    ['mars', 'mars-height', '#f69560', '#fff1db', .045],
    ['jupiter', null, '#eab883', '#fff6e8', 0],
    ['basalt', 'basalt-data', '#ff5625', '#876257', .11],
    ['giant', null, '#cc78ff', '#bd86ff', .62],
    ['luna', 'luna-height', '#c4ccd9', '#dad2c5', 0],
    ['ice', 'ice-data', '#48cfff', '#148aca', .95],
    ['city', 'city-data', '#67dfff', '#b5c5ed', .18],
];

export function random(seed) {
    let n = seed >>> 0;
    return () => ((n = (Math.imul(n, 1664525) + 1013904223) >>> 0) / 4294967296);
}

// Share only active maps. Drop GPU references when the last user leaves a sector.
const maps = new Map();
const loader = new T.TextureLoader();
export function mapsReady() {
    if (!maps.has('veil')) return false;
    for (const {texture} of maps.values()) {
        if (!texture.image && !texture.userData.failed) return false;
    }
    return true;
}

export function useMaps(names) {
    const key = names.filter(Boolean).join(',');
    const invalidate = useThree(s => s.invalidate);
    const [set, update] = useState(null);
    useEffect(() => {
        const textures = {};
        const list = [...new Set(key.split(',').filter(Boolean))];
        for (const name of list) {
            if (!maps.has(name)) {
                const texture = loader.load(`/assets/cosmos-flight/${name}.webp`, invalidate, undefined, () => {
                    texture.userData.failed=true;
                    invalidate();
                });
                if (name!=='rings') texture.wrapS = T.RepeatWrapping;
                texture.anisotropy = 4;
                if (/^(hull|bennu)/.test(name)) texture.wrapT = T.RepeatWrapping;
                if (!/normal|data|relief|cloud|height/.test(name)) texture.colorSpace = T.SRGBColorSpace;
                maps.set(name, { texture, users: 0 });
            }
            const entry = maps.get(name);
            entry.users++;
            textures[name] = entry.texture;
        }
        update({ key, textures });
        return () => list.forEach(name => {
            const entry = maps.get(name);
            if (--entry.users === 0) {
                entry.texture.dispose();
                maps.delete(name);
            }
        });
    }, [key, invalidate]);
    return set?.key === key ? set.textures : null;
}

// World-space light and axial tilt are shared by both sides of the ring shadow.
export const sunlight = new T.Vector3(-8,4,3);
const tilt = new T.Euler(.34,0,-.29);
const pole = new T.Vector3(0,1,0).applyEuler(tilt);
const vertex = `
    varying vec3 vN, vP, vLocal;
    void main(){
        vec4 p=modelViewMatrix*vec4(position,1.);
        vP=p.xyz; vN=normalMatrix*normal; vLocal=normalize(mat3(modelMatrix)*position)*length(position);
        gl_Position=projectionMatrix*p;
    }`;
const halo = `
    varying vec3 vN,vP;
    varying vec3 vLocal;
    uniform vec3 tint, sunDir;
    void main(){
        vec3 n=normalize(vN);
        float grazing=abs(dot(n,normalize(vP)));
        float altitude=max(0.,1.058*sqrt(max(0.,1.-grazing*grazing))-1.);
        float sun=.022+.978*smoothstep(-.26,.56,dot(normalize(vLocal),sunDir));
        float edge=exp(-130.*altitude)*(1.-smoothstep(.032,.058,altitude));
        gl_FragColor=vec4(mix(tint,vec3(1.),.26*edge)*1.5,edge*sun);
        #include <colorspace_fragment>
    }`;
const rings = `
    varying vec3 vLocal,vP,vN;
    uniform sampler2D profile;
    uniform vec3 sunDir;
    void main(){
        float r=length(vLocal);
        vec4 band=texture2D(profile,vec2(r-1.16,.5));
        float shadow=length(cross(vLocal,sunDir));
        float lit=dot(vLocal,sunDir)<0.?smoothstep(.96,1.025,shadow):1.;
        float inclination=max(.12,abs(dot(normalize(vN),normalize(vP))));
        float opacity=1.-pow(max(0.,1.-band.a),.54/inclination);
        float phase=dot(normalize(vP),mat3(viewMatrix)*sunDir);
        float scatter=.12*pow(max(0.,phase),6.);
        vec3 dust=mix(vec3(.12,.15,.19),band.rgb*2.65,.86);
        gl_FragColor=vec4(dust*mix(vec3(.045,.065,.11),vec3(1.+scatter),lit),opacity);
        #include <colorspace_fragment>
    }`;

function RingDust({level,flight}) {
    const belt=useRef();
    const count=level*750;
    useEffect(() => {
        const rand = random(52);
        const stone=new T.Object3D();
        for(let i=0;i<count;i++){
            const a=rand()*Math.PI*2;
            const r=rand()<.68 ? 1.4+rand()*.41 : 1.91+rand()*.18;
            const s=.0007+.004*Math.pow(rand(),3);
            stone.position.set(r*Math.cos(a),r*Math.sin(a),.026*(rand()-.5));
            stone.rotation.set(a,i,rand()*6);
            stone.scale.set(s,s*.7,s*1.5);
            stone.updateMatrix();
            belt.current.setMatrixAt(i,stone.matrix);
        }
        belt.current.instanceMatrix.needsUpdate=true;
        belt.current.computeBoundingSphere();
    }, [count]);
    useFrame(()=>{belt.current.rotation.z=flight.time*.018;});
    return <instancedMesh ref={belt} args={[undefined,undefined,count]}>
        <icosahedronGeometry args={[1,0]}/><meshStandardMaterial color="#e5d9c6" roughness={.89}/>
    </instancedMesh>;
}

export function Planet({ type, flight, level }) {
    const [surface, data, air, color, clouds] = worlds[type];
    const relief = type===3 || type===7;
    const normal = data && `${relief ? surface : data}-normal`;
    const cloud = level>=2 ? 'cloud-hd' : 'cloud';
    const night = level>=2 ? 'night-hd' : 'night';
    const maps = useMaps([surface,data,level>0 && normal,clouds && cloud,type===0 && night,
        type===1 && 'rings','moon',level>0 && 'moon-normal']);
    const globe = useRef(), sky = useRef(), moons = useRef(), system = useRef();
    const segments = [64,112,192,256][level];
    const ringed = type === 1;
    const active = type === 5 || type === 9;
    const uniforms = useMemo(()=>({
        tint:{value:new T.Color(air)}, sunDir:{value:sunlight.clone().normalize()},
        axis:{value:pole}, profile:{value:maps?.rings}, flightTime:{value:0},
        weather:{value:maps?.[cloud]}, cloudShift:{value:0}, satellite:{value:new T.Vector3()},
    }),[maps,air,cloud]);
    const shade=useMemo(()=>shader=>{
        Object.assign(shader.uniforms,uniforms);
        shader.vertexShader='varying vec3 planetN;\n'+shader.vertexShader.replace('#include <begin_vertex>',
            '#include <begin_vertex>\nplanetN=normalize(mat3(modelMatrix)*normal);');
        shader.fragmentShader=`
            varying vec3 planetN;
            uniform vec3 tint,sunDir,axis,satellite;
            uniform float flightTime,cloudShift;
            uniform sampler2D profile,weather;
        `+shader.fragmentShader;
        if(!data) shader.fragmentShader=shader.fragmentShader.replace('#include <map_fragment>',`
            vec2 bandUV=vMapUv;
            bandUV.x+=.008*sin(bandUV.y*63.+flightTime*.17)+.003*sin(bandUV.y*141.-flightTime*.11);
            diffuseColor*=texture2D(map,bandUV);
        `);
        if(active) shader.fragmentShader=shader.fragmentShader.replace('#include <emissivemap_fragment>',
            'totalEmissiveRadiance*=smoothstep(.08,.47,texture2D(emissiveMap,vEmissiveMapUv).b);');
        if(type===0) shader.fragmentShader=shader.fragmentShader.replace('#include <roughnessmap_fragment>',`
            #include <roughnessmap_fragment>
            roughnessFactor=max(.32,roughnessFactor);
        `).replace('#include <emissivemap_fragment>',`
            #include <emissivemap_fragment>
            totalEmissiveRadiance*=1.-smoothstep(-.21,.06,dot(planetN,sunDir));
        `);
        shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',`
            vec3 radial=normalize(planetN);
            float daylight=dot(radial,sunDir);
            vec3 toMoon=satellite-radial;
            float penumbra=length(cross(toMoon,sunDir));
            if(dot(toMoon,sunDir)>0. && daylight>0.) outgoingLight*=mix(.06,1.,smoothstep(.083,.103,penumbra));
            ${ringed ? `
                float ray=-dot(radial,axis)/dot(sunDir,axis);
                float radius=length(radial+ray*sunDir);
                float depth=texture2D(profile,vec2(clamp(radius-1.16,0.,1.),.5)).a;
                if(ray>0. && radius>1.16 && radius<2.16) outgoingLight*=1.-.76*depth;
            ` : ''}
            ${clouds ? `
                vec2 shadowOffset=vec2(.0016,.0008)/max(.26,daylight);
                float shade=texture2D(weather,vMapUv+vec2(cloudShift,0.)+shadowOffset).g;
                outgoingLight*=1.-shade*.34*smoothstep(-.15,.42,daylight);
            ` : ''}
            ${type!==7 ? `
                float rim=1.-clamp(dot(mat3(viewMatrix)*radial,normalize(vViewPosition)),0.,1.);
                float sun=smoothstep(-.26,.45,daylight);
                outgoingLight+=tint*(.014+.986*sun)*(.105*pow(rim,2.4)+1.18*pow(rim,9.));
                outgoingLight+=vec3(.19,.055,.013)*exp(-abs(daylight)*17.)*rim;
            ` : ''}
            #include <opaque_fragment>`);
    },[uniforms,active,ringed,clouds,type,data]);
    useFrame(() => {
        if (!globe.current) return;
        const t = flight.time;
        uniforms.flightTime.value=t;
        globe.current.rotation.y = -1.65+t*.009;
        if (sky.current) {
            sky.current.rotation.y = -1.6+t*(type===3 ? .045 : .014);
            uniforms.cloudShift.value=(globe.current.rotation.y-sky.current.rotation.y)/(2*Math.PI);
        }
        moons.current.rotation.y = t*.019;
        uniforms.satellite.value.copy(moons.current.children[0].position)
            .applyQuaternion(moons.current.quaternion).applyQuaternion(system.current.quaternion);
    });
    if (!maps) return null;
    const polarRadius=ringed ? .902 : type===4 ? .935 : 1;
    return <group ref={system} rotation={ringed ? tilt : [.09,0,.17]}>
        <mesh ref={globe} scale-y={polarRadius}>
            <sphereGeometry args={[1,segments,segments/2]}/>
            <meshStandardMaterial map={maps[surface]} color={color} roughness={type===8 ? .39 : data ? .93 : .75}
                roughnessMap={relief ? null : maps[data] ?? null} normalMap={maps[normal] ?? null}
                normalScale={relief ? [.57,.57] : [.36,.36]} displacementMap={relief ? maps[data] : null} displacementScale={.009}
                emissive={type===5 ? '#ff4d0b' : type===9 ? '#72ecff' : '#ffe6d4'}
                emissiveMap={active ? maps[data] : maps[night] ?? null} emissiveIntensity={active ? 3.8 : type===0 ? 2 : 0}
                customProgramCacheKey={()=>`flight-planet-${type}`} onBeforeCompile={shade}/>
        </mesh>
        {Boolean(clouds) && <mesh ref={sky} scale={1.009}>
            <sphereGeometry args={[1,segments,segments/2]}/>
            <meshStandardMaterial transparent opacity={clouds} depthWrite={false} color={type===3 ? '#ff9862' : '#ffffff'}
                emissive={type===6 ? '#b54cff' : '#000000'} alphaMap={maps[cloud]}/>
        </mesh>}
        {type!==7 && <mesh scale={[1.058,1.058*polarRadius,1.058]}>
            <sphereGeometry args={[1,segments,segments/2]}/>
            <shaderMaterial vertexShader={vertex} fragmentShader={halo} uniforms={uniforms}
                transparent depthWrite={false} blending={T.AdditiveBlending} side={T.BackSide}/>
        </mesh>}
        {ringed && <group rotation-x={-Math.PI/2}>
            <mesh><ringGeometry args={[1.16,2.16,320]}/>
                <shaderMaterial vertexShader={vertex} fragmentShader={rings} uniforms={uniforms} side={T.DoubleSide} transparent depthWrite={false}/>
            </mesh>
            {level>0 && <RingDust level={level} flight={flight}/>}
        </group>}
        <group ref={moons} rotation-z={type===0 ? -.76 : -.42}>
            {(type===4 ? [1.39,1.73,2.16] : [1.53]).map((r,i) =>
                <mesh key={i} position={[-r,i*.24,i*.55+.33]} scale={.094+i*.018}>
                    <sphereGeometry args={[1,64,40]}/><meshStandardMaterial map={maps.moon} normalMap={maps['moon-normal'] ?? null}/>
                </mesh>)}
        </group>
    </group>;
}
