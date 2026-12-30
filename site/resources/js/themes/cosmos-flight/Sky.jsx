import { useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import * as T from 'three';
import { random, useMaps } from './worlds';

const starVert = `
    uniform float t,travel,warp,ratio;
    attribute vec3 tint;
    attribute float depth;
    varying vec3 hue;
    void main(){
        vec3 p=position;
        if(depth>0.) p.z=-mod(-p.z-travel,depth);
        float size=tint.g;
        float twinkle=.84+.16*sin(t*1.35+position.y*7.);
        hue=tint*twinkle*(depth>0.?smoothstep(0.,2.,-p.z)*(1.-smoothstep(.75,1.,-p.z/depth)):1.);
        gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);
        gl_PointSize=ratio*(.79+size*2.4+smoothstep(1.05,1.4,size)*4.+warp*2.+(depth>0.?min(2.,16./max(1.,-p.z)):0.));
    }`;
const starFrag = `
    varying vec3 hue;
    void main(){
        vec2 d=gl_PointCoord-.5;
        float r=dot(d,d);
        float rays=exp(-min(abs(d.x),abs(d.y))*29.)*exp(-r*13.);
        float a=exp(-r*24.)+.26*rays*smoothstep(.88,1.33,hue.g);
        gl_FragColor=vec4(hue,a*.66);
        #include <colorspace_fragment>
    }`;
const lineVert = `
    attribute float tail;
    uniform float travel, stretch;
    varying float alpha;
    void main(){
        vec3 p=position;
        float z=mod(-p.z-travel,80.);
        p.z=-z-tail*(stretch*34.+.18);
        alpha=(1.-tail)*(.12+.88*stretch)*smoothstep(0.,3.,z)*(1.-smoothstep(55.,80.,z));
        gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);
    }`;
const lineFrag = `
    varying float alpha;
    void main(){gl_FragColor=vec4(.42,.79,1.,alpha);}`;
const skyVert = `
    varying vec2 tex;
    void main(){ tex=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`;
const skyFrag = `
    varying vec2 tex;
    uniform sampler2D veil;
    uniform float t,warp,amount;
    uniform vec3 tone;
    float hash(vec2 p){
        vec3 a=fract(vec3(p.xyx)*.1031);
        a+=dot(a,a.yzx+33.33);
        return fract((a.x+a.y)*a.z);
    }
    float noise2(vec2 p){
        vec2 i=floor(p),f=fract(p);
        f=f*f*(3.-2.*f);
        return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),
                   mix(hash(i+vec2(0,1)),hash(i+vec2(1)),f.x),f.y);
    }
    void main(){
        vec2 p=tex-.5;
        float r=length(p);
        vec2 q=vec2(atan(p.y,p.x)/6.283+.5, .15/(r+.04)-t*1.9);
        float haze=noise2(tex*9.+t*.012)+.5*noise2(tex*21.-t*.014);
        vec3 a=texture2D(veil,tex+vec2(.035*sin(t*.024),.025*cos(t*.02))+.029*haze).rgb;
        vec3 b=texture2D(veil,vec2(1.-tex.y,tex.x)*.84+vec2(.11,.06*sin(t*.033))).rgb;
        float extinction=noise2(tex*18.+haze*.7)+.4*noise2(tex*53.+haze);
        vec3 dust=exp(-vec3(.68,.94,1.3)*smoothstep(.48,1.18,extinction));
        vec3 sky=vec3(.00022,.00042,.0011)+(a*(.48+.38*haze)+b*.09)*amount*tone*dust;
        if(warp>.001){
            vec3 rays=texture2D(veil,fract(q)).bgr;
            sky+=warp*(.07+rays*4.)*vec3(.24,.56,1.)*smoothstep(.005,.15,r);
        }
        gl_FragColor=vec4(sky,1.);
        #include <colorspace_fragment>
    }`;

function stars(count) {
    const rand = random(748);
    const pos = [], colors = [], depths = [], lines = [], tails = [];
    const palette = ['#d3efff','#f3f5ff','#ffdb95','#90baff','#ffd2c9'];
    for (let i=0; i<count; i++) {
        const depth = i%37===0 ? 80 : i%8===0 ? 450 : 0;
        const z=depth ? rand()*depth : 940;
        const x=(rand()-.5)*(depth || z)*3, y=(rand()-.5)*(depth || z)*1.62;
        pos.push(x,y,-z);
        depths.push(depth);
        const light=.046+Math.pow(rand(),8)*1.4;
        const c=new T.Color(palette[Math.floor(rand()*5)]).multiplyScalar(light);
        colors.push(c.r,c.g,c.b);
        if (depth===80) {
            lines.push(x,y,-z,x,y,-z);
            tails.push(0,1);
        }
    }
    return [pos,colors,depths,lines,tails].map(a=>new Float32Array(a));
}

const billboard = `
    varying vec2 tex;
    void main(){
        tex=uv;
        vec4 center=modelViewMatrix*vec4(0.,0.,0.,1.);
        center.xy+=position.xy;
        gl_Position=projectionMatrix*center;
    }`;
const corona = `
    varying vec2 tex;
    uniform float t;
    void main(){
        vec2 p=tex*2.-1.;
        float r=length(p);
        float a=atan(p.y,p.x);
        float plasma=.75+.14*sin(23.*a+t*.26)+.08*cos(65.*a-t*.43)+.03*sin(113.*a);
        float disc=1.-smoothstep(.043,.047,r);
        float rays=exp(-r*14.)*plasma;
        float streak=exp(-abs(p.y)*165.-abs(p.x)*4.);
        vec3 light=vec3(3.2,2.1,1.3)*disc+vec3(1.,.61,.3)*(rays*1.6+.19*exp(-r*6.));
        light+=vec3(.16,.3,.53)*streak;
        gl_FragColor=vec4(light,1.-smoothstep(.54,.99,r));
        #include <colorspace_fragment>
    }`;
const tailFrag=`
    varying vec2 tex;
    uniform float t;
    void main(){
        float x=.91-tex.x;
        float y=tex.y-.5;
        float core=exp(-length(vec2(x*6.,y))*21.);
        float width=.014+.23*max(0.,x);
        float dust=exp(-abs(y-x*x*.21)/width);
        float ion=exp(-abs(y+.004*sin(x*40.-t*3.))/(.009+width*.24));
        vec3 color=vec3(.16,.44,1.)*ion+vec3(.43,.58,.67)*dust*.54;
        color*=smoothstep(-.01,.01,x)*pow(max(0.,1.-x),2.1);
        gl_FragColor=vec4(color+core*2.,1.);
        #include <colorspace_fragment>
    }`;

export default function Sky({flight, prefs, level}) {
    const root=useRef(), comet=useRef(), sun=useRef();
    const maps=useMaps(['veil','galaxy']);
    const count=Math.floor([4200,9600,18000,32000][level]*prefs.stars);
    const [positions,tint,depth,lines,tail]=useMemo(()=>stars(count),[count]);
    const uniforms=useMemo(()=>({
        travel:{value:0},t:{value:0},warp:{value:0},stretch:{value:0},ratio:{value:1},veil:{value:null},
        amount:{value:1},tone:{value:new T.Color()},
    }),[]);
    // Keep a single set of live uniforms across the sky, stars and warp trails.
    const materialArgs=useMemo(()=>[{uniforms}], [uniforms]);
    useFrame(({camera,gl})=>{
        const {time,warp,distance,sector}=flight;
        root.current.position.copy(camera.position);
        root.current.position.x*=.45;
        root.current.position.y*=.45;
        uniforms.travel.value=distance;
        uniforms.t.value=time;
        uniforms.ratio.value=gl.getPixelRatio();
        uniforms.warp.value=warp;
        uniforms.stretch.value=Math.max(warp,(prefs.speed-1)*.025);
        // Dark sky near bright planets, more visible interstellar dust between encounters.
        const exposure=T.MathUtils.smoothstep(flight.phase,42,70)*(1-T.MathUtils.smoothstep(flight.phase,flight.length-34,flight.length));
        uniforms.amount.value=prefs.nebula ? .038+exposure*.34 : 0;
        const skyPhase=sector+T.MathUtils.smoothstep(flight.phase,flight.length-34,flight.length);
        uniforms.tone.value.setRGB(1+.56*Math.sin(skyPhase*4),1+.45*Math.sin(skyPhase*2),1);
        sun.current.position.set(-260+112*Math.sin(skyPhase*2.35),128+75*Math.sin(skyPhase*1.72),-555);
        uniforms.veil.value=maps?.veil ?? null;
        const x=(time%73-34)*77;
        comet.current.position.set(x,122-x*.27,-460);
    });
    return <group ref={root}>
        {maps && <mesh position-z={-1100} renderOrder={-100}>
            <planeGeometry args={[3900,2050]}/>
            <shaderMaterial vertexShader={skyVert} fragmentShader={skyFrag} args={materialArgs} depthWrite={false}/>
        </mesh>}
        {maps && prefs.nebula && [[-452,-45,-800],[320,-184,-864]].map(([x,y,z])=>
            <mesh key={x} position={[x,y,z]} rotation-z={x*.001}>
                <planeGeometry args={[243,87]}/>
                <meshBasicMaterial map={maps.galaxy} transparent opacity={.19} depthWrite={false} blending={T.AdditiveBlending}/>
            </mesh>)}
        <points frustumCulled={false}>
            <bufferGeometry>
                <bufferAttribute attach="attributes-position" args={[positions,3]}/>
                <bufferAttribute attach="attributes-tint" args={[tint,3]}/>
                <bufferAttribute attach="attributes-depth" args={[depth,1]}/>
            </bufferGeometry>
            <shaderMaterial args={materialArgs} vertexShader={starVert} fragmentShader={starFrag}
                transparent blending={T.AdditiveBlending} depthWrite={false}/>
        </points>
        <lineSegments frustumCulled={false}>
            <bufferGeometry>
                <bufferAttribute attach="attributes-position" args={[lines,3]}/>
                <bufferAttribute attach="attributes-tail" args={[tail,1]}/>
            </bufferGeometry>
            <shaderMaterial args={materialArgs} vertexShader={lineVert} fragmentShader={lineFrag}
                transparent depthWrite={false} blending={T.AdditiveBlending}/>
        </lineSegments>
        <mesh ref={sun}>
            <planeGeometry args={[306,306]}/>
            <shaderMaterial vertexShader={billboard} fragmentShader={corona} args={materialArgs}
                transparent depthWrite={false} blending={T.AdditiveBlending}/>
        </mesh>
        <group ref={comet} rotation-z={-.26}>
            <mesh position-x={-41}>
                <planeGeometry args={[100,17]}/>
                <shaderMaterial vertexShader={skyVert} fragmentShader={tailFrag} args={materialArgs}
                    transparent depthWrite={false} blending={T.AdditiveBlending}/>
            </mesh>
        </group>
    </group>;
}
