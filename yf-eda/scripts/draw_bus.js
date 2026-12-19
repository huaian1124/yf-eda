// 仅对本次新建的未接线种子执行，先核对主电路再绘制。
const before=await read();
need(!before.wires.length&&!before.flags.length&&!before.texts.length&&!before.dividers.length,'种子必须是仅放置器件的单页');
const ids=new Map(before.parts.map(c=>[c.ref,c.id]));
need(ids.size===before.parts.length&&ids.size===Object.keys(args.parts).length,'清单长度');
for (const p of before.parts) {
 const spec=args.parts[p.ref];
 need(spec&&p.supplier===spec.code&&p.bom===spec.fit&&p.name===spec.caption,'料号或装配不符 '+p.ref)
}
for(const [ref,nums] of Object.entries(args.nc)){
 const pins=await C.getAllPinsByPrimitiveId(ids.get(ref));
 const nc=new Set(nums);
 for(const pin of pins)if(nc.has(pin.getState_PinNumber())){
  need(await eda.sch_PrimitivePin.modify(pin,{noConnected:true}),'空脚设置失败');
  nc.delete(pin.getState_PinNumber());
 }
 need(!nc.size,'指定空脚缺失 '+ref);
}
const routes=new Map();
for(const f of args.flags){
 let c;
 if(f.direction){
  c=await C.create({libraryUuid:f.libraryUuid,uuid:f.uuid},f.x,f.y,undefined,f.rotation,false,false,false);
  need(c,'跨页端口');
  c.setState_Name(f.net);await c.done();
  const v=await C.get(c.getState_PrimitiveId());
  const [q]=await C.getAllPinsByPrimitiveId(v.getState_PrimitiveId());
  need(v.getState_ComponentType()==='offPageConnector'&&v.getState_Name()===f.net&&q.getState_X()===f.x&&q.getState_Y()===f.y,'端口偏位');
 }else c=await C.createNetFlag((f.net==='GND'||f.ground)?'Ground':'Power',f.net,f.x,f.y,(f.net==='GND'||f.ground)?f.rotation:(360-f.rotation)%360,false);
 need(c,'电源或地符号');
}
for(const w of args.routes){
 const v=await W.create(w.paths.length===1?w.paths[0]:w.paths,w.label?w.net:undefined,'#225473',1);
 need(v,'导线 '+w.net);routes.set(v.getState_PrimitiveId(),w);
}
need(await eda.sch_Document.save(),"连线后保存失败");
let s=await read();
for(let i=0;i<15&&(s.wires.length!==routes.size||s.flags.length!==args.flags.length);i++){await new Promise(r=>setTimeout(r,350));s=await read()}
need(s.wires.length===routes.size&&s.flags.length===args.flags.length,JSON.stringify([s.wires.length,routes.size,s.flags.length,args.flags.length]));
async function fmt(p,key,x,y,fontSize,color,alignMode=2,valueVisible=true,rotation=0,value){
 const a=s.attrs.find(a=>a.parent===p.id&&a.key===key);
 need(a,'缺少属性 '+key);
 const spec={x,y,alignMode,fontSize,color,keyVisible:false,valueVisible,rotation,bold:false,fontName:'Arial'};
 if(value!==undefined)spec.value=value;
 need(await A.modify(a.id,spec),'属性写入');
}
for(const p of s.parts){
 const [r,v]=args.attrs[p.ref];
 await fmt(p,'Designator',...r);await fmt(p,'Name',...v);
}
for(const f of s.flags){
 const spec=args.flags.find(a=>a.x===f.x&&a.y===f.y),x=f.x,y=f.y;
 need(spec&&spec.net===f.net,'端口网名改变');
 if(spec.direction){
    const left=spec.side==='LEFT';
    await fmt(f,'Name',x+(left?-20:20),y,11,'#813811',left?8:2);
 }else if(spec.ground){
    // 水平引出的地符号要把网名放在符号外侧，避开返回导线。
    const left=spec.rotation===90;
    await fmt(f,'Name',x+(left?-27:spec.rotation===270?27:21),y+(spec.rotation?0:-15),9,'#334F66',left?8:2);
 }
 else if(f.net==='GND')await fmt(f,'Name',x,y,8,'#191919',5,false);
 else if(spec.rotation===270)await fmt(f,'Name',x+18,y,9,'#191919',2);
 else if(spec.rotation)await fmt(f,'Name',x-17,y,9,'#191919',8);
 else await fmt(f,'Name',x,y+19,9,'#191919',5);
}
for(const w of s.wires){
 const p=routes.get(w.id),lab=p.label;
 if(lab)await fmt(w,'Name',lab[0],lab[1],9,'#873316',3,true,lab[2],p.net);
}
for (const [pts,col,width,fill]of args.polys)need(await eda.sch_PrimitivePolygon.create(pts,col,fill,width),'分割线');
for(const [x,y,content,fontSize,color,rot,bold,fontName]of args.texts)
 need(await eda.sch_PrimitiveText.create(x,y,content,rot,color,fontName,fontSize,bold,false,false,2),'标注 '+content);
return await eda.sch_Document.save();
