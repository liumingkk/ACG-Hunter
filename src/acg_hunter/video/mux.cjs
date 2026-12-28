'use strict';
// Copy compressed MP4 packets with their original timestamps. No decoder or encoder.
const [lib, mode, file, audio, dest] = process.argv.slice(2);
const M = require(lib);
const inputs = [];
function open(path) {
    const i = new M.Input({formats: [M.MP4], source: new M.FilePathSource(path)});
    inputs.push(i);
    return i;
}
async function describe(input) {
    const v = await input.getPrimaryVideoTrack();
    const a = await input.getPrimaryAudioTrack();
    if (!v || !a) throw Error('missing tracks');
    const res = {width: await v.getDisplayWidth(), height: await v.getDisplayHeight(),
        video: await v.getCodec(), audio: await a.getCodec()};
    if (!res.video || !res.audio || !res.width || !res.height) throw Error('invalid tracks');
    for (const [key, track] of [['video',v],['audio',a]]) {
        const sink = new M.EncodedPacketSink(track);
        const first = await sink.getFirstPacket();
        const end = await track.computeDuration();
        if (!first?.byteLength || !Number.isFinite(end) || end <= 0) throw Error('empty track');
        const last = await sink.getPacket(Math.max(0,end - .001));
        if (!last?.byteLength) throw Error('incomplete track');
        res[key + '_seconds'] = Math.round(end * 1000) / 1000;
    }
    return res;
}
async function copy(track, source) {
    const decoderConfig = await track.getDecoderConfig();
    if (!decoderConfig) throw Error('codec config');
    let count=0;
    try {
        for await (const packet of new M.EncodedPacketSink(track).packets()) {
            if (!packet.byteLength) throw Error('empty packet');
            await source.add(packet, count++ === 0 ? {decoderConfig} : undefined);
        }
        if (!count) throw Error('missing packets');
    } finally { source.close(); }
}
async function main() {
    if (mode === 'doctor') return {mux:'Mediabunny 1.66.8', node:process.version};
    const input=open(file);
    if (mode==='verify') return describe(input);
    if (mode!=='merge') throw Error('invalid action');
    const video=await input.getPrimaryVideoTrack();
    const sound=await open(audio).getPrimaryAudioTrack();
    if (!video || !sound) throw Error('missing tracks');
    const v=new M.EncodedVideoPacketSource(await video.getCodec());
    const a=new M.EncodedAudioPacketSource(await sound.getCodec());
    const output=new M.Output({format:new M.Mp4OutputFormat({fastStart:false}),
        target:new M.FilePathTarget(dest)});
    output.addVideoTrack(v,{rotation:await video.getRotation()});
    output.addAudioTrack(a);
    await output.start();
    await Promise.all([copy(video,v),copy(sound,a)]);
    await output.finalize();
    const res=await describe(open(dest));
    for (const [key,track] of [['video',video],['audio',sound]]) {
        if (Math.abs(res[key+'_seconds']-await track.computeDuration())>.25) throw Error('duration mismatch');
    }
    return res;
}
main().then(r=>console.log(JSON.stringify(r))).catch(err=>{
    console.error(err.message);process.exitCode=1;
}).finally(()=>{ for(const i of inputs)i.dispose(); });
