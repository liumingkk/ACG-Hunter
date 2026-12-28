const M=require(process.argv[2]);
const h=x=>Buffer.from(x,'hex');
// Solid 16x16 AVC frame, AAC silent frames. Test packet copying without a codec runtime.
function rbsp(s) {
    s+='1';while(s.length%8)s+='0';
    return Buffer.from(s.match(/.{8}/g).map(x=>parseInt(x,2)));
}
const sps=Buffer.concat([h('6742000a'),rbsp('1111'+'010'+'0'+'11'+'1'+'1'+'0'+'0')]);
const pps=Buffer.concat([h('68'),rbsp('11'+'00'+'111'+'0'+'00'+'111'+'000')]);
const avcc=Buffer.concat([h('0142000affe100'),Buffer.from([sps.length]),sps,h('0100'),Buffer.from([pps.length]),pps]);
const slice='1'+'011'+'1'+'0000'+'1'+'0000'+'00'+'1'+'000011010';
const head=Buffer.from(slice.padEnd(Math.ceil(slice.length/8)*8,'0').match(/.{8}/g).map(x=>parseInt(x,2)));
const idr=Buffer.concat([h('65'),head,Buffer.alloc(256,90),Buffer.alloc(128,128),h('80')]);
const len=Buffer.alloc(4);len.writeUInt32BE(idr.length);
async function create(which,frag){
    const out=new M.Output({format:new M.Mp4OutputFormat({fastStart:frag?'fragmented':false,minimumFragmentDuration:.25}),target:new M.FilePathTarget(which+(frag?'f':'')+'.mp4')});
    const v=new M.EncodedVideoPacketSource('avc'),a=new M.EncodedAudioPacketSource('aac');
    if(which.includes('v'))out.addVideoTrack(v);
    if(which.includes('a'))out.addAudioTrack(a);
    await out.start();
    const jobs=[];
    if(which.includes('v'))jobs.push((async()=>{for(let i=0;i<25;i++)await v.add(new M.EncodedPacket(Buffer.concat([len,idr]),'key',i/25,1/25),{decoderConfig:{codec:'avc1.42000a',codedWidth:16,codedHeight:16,description:avcc}});v.close()})());
    if(which.includes('a'))jobs.push((async()=>{for(let i=0;i<47;i++)await a.add(new M.EncodedPacket(h('211004608c1c'),'key',i*1024/48000,1024/48000),{decoderConfig:{codec:'mp4a.40.2',sampleRate:48000,numberOfChannels:2,description:h('1190')}});a.close()})());
    await Promise.all(jobs);
    await out.finalize();
}
(async()=>{for(let t of ['v','a','va'])for(let f of [true,false])await create(t,f)})().catch(e=>{console.error(e);process.exitCode=1});
