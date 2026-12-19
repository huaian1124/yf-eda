const args=__CLI__.args, S=eda.dmt_Schematic, E=eda.dmt_EditorControl, C=eda.sch_PrimitiveComponent,W=eda.sch_PrimitiveWire,A=eda.sch_PrimitiveAttribute;
function need(cond,msg){if(!cond)throw Error(msg)}
const project=await eda.dmt_Project.getCurrentProjectInfo(), page=await S.getCurrentSchematicPageInfo();
need(await eda.sys_Environment.isHalfOfflineMode()||await eda.sys_Environment.isOfflineMode(),"not a local project");
need(project?.uuid===args.project && page?.uuid===args.page && page.parentSchematicName===args.sch && page.name===args.name,"wrong sheet");
async function read(){
 const parts=[], wires=[], attrs=[], flags=[], texts=[],dividers=[];
 for(const shape of await eda.sch_PrimitivePolygon.getAll()){
    dividers.push({id:shape.getState_PrimitiveId(),line:shape.getState_Line(),color:shape.getState_Color(),fill:shape.getState_FillColor(),width:shape.getState_LineWidth()});
 }
 for(const t of await eda.sch_PrimitiveText.getAll()){
   texts.push({id:t.getState_PrimitiveId(),text:t.getState_Content(),x:t.getState_X(),y:t.getState_Y(),align:t.getState_AlignMode(),size:t.getState_FontSize(),rotation:t.getState_Rotation(),bold:t.getState_Bold()});
 }
 for(const c of await C.getAll()){
  if(c.getState_ComponentType()==="sheet")continue;
  const id=c.getState_PrimitiveId(),pins=[];
  if(["netflag","netport","offPageConnector"].includes(c.getState_ComponentType())){
    flags.push({kind:c.getState_ComponentType(),id,net:c.getState_ComponentType()==="offPageConnector"?c.getState_Name():c.getState_Net(),x:c.getState_X(),y:c.getState_Y(),rotation:c.getState_Rotation(),mirror:c.getState_Mirror(),symbol:c.getState_Symbol()});
    continue;
  }
  need(c.getState_ComponentType()==="part","unknown object "+id);
  for(const p of await C.getAllPinsByPrimitiveId(id)){
   pins.push({number:p.getState_PinNumber(),name:p.getState_PinName(),x:p.getState_X(),y:p.getState_Y(),rotation:p.getState_Rotation(),nc:p.getState_NoConnected()??null});
  }
  parts.push({id,bom:c.getState_AddIntoBom(),mpn:c.getState_ManufacturerId(),ref:c.getState_Designator(),name:c.getState_Name(),device:c.getState_Component(),symbol:c.getState_Symbol(),footprint:c.getState_Footprint(),supplier:c.getState_SupplierId(),x:c.getState_X(),y:c.getState_Y(),rotation:c.getState_Rotation(),mirror:c.getState_Mirror(),pins});
 }
 for(const w of await W.getAll())wires.push({id:w.getState_PrimitiveId(),line:w.getState_Line(),net:w.getState_Net()});
 for(const a of await A.getAll()){
  let key=a.getState_Key(),parent=a.getState_ParentPrimitiveId();
  if(parts.some(p=>p.id===parent)||wires.some(w=>w.id===parent)||flags.some(p=>p.id===parent)||key==="NET"){
    if(a.getState_ValueVisible()||a.getState_KeyVisible()||["NET","Designator","Name","Value"].includes(key))
     attrs.push({parent,id:a.getState_PrimitiveId(),key,value:a.getState_Value(),x:a.getState_X(),y:a.getState_Y(),shown:a.getState_ValueVisible(),align:a.getState_AlignMode(),size:a.getState_FontSize(),rotation:a.getState_Rotation()});
  }
 }
 return {project:project.uuid,page:page.uuid,parts,wires,attrs,flags,texts,dividers};
}

const state=await read();
state.partNames=Object.fromEntries((await C.getAll()).filter(c=>c.getState_ComponentType()==='part')
 .map(c=>[c.getState_PrimitiveId(),c.getState_SubPartName?.()??null]));
const boxes={};
for (const obj of [...state.parts,...state.flags,...state.texts,...state.attrs.filter(a=>a.shown&&a.value)]){
  boxes[obj.id]=await eda.sch_Primitive.getPrimitivesBBox([obj.id]);
}
const violations=await eda.sch_Drc.check(true,false,true);
const passed=await eda.sch_Drc.check(true,false,false);
const enet=await eda.sch_ManufactureData.getNetlistFile('yf-eda','JLCEDA');
const svg=await eda.sch_ManufactureData.getSvgFile('yf-eda');
const bom=await eda.sch_ManufactureData.getBomFile("yf-eda","csv");
need(enet?.size && svg?.size && bom?.size,"export missing");
return {embedded:await eda.sch_PrimitiveObject.getAllPrimitiveId(),state,boxes,frame:page.titleBlockData,violations,passed,netlist:await enet.text(),svg:await svg.text(),bom:await bom.text()};
