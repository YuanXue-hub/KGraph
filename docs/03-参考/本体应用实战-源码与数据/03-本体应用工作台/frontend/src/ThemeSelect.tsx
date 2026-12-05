import {useEffect,useId,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {Check,ChevronDown} from 'lucide-react';

export function ThemeSelect({label,value,options,onChange,disabled=false}:{
 label:string;value:string;options:{value:string;label:string}[];onChange:(value:string)=>void;disabled?:boolean
}){
 const id=useId(),trigger=useRef<HTMLButtonElement>(null),menu=useRef<HTMLDivElement>(null);
 const [open,setOpen]=useState(false),[active,setActive]=useState(0);
 const [position,setPosition]=useState({left:0,top:0,width:0});
 const selected=options.findIndex(option=>option.value===value);
 function show(){
  if(disabled||!trigger.current)return;
  const rect=trigger.current.getBoundingClientRect(),width=Math.max(rect.width,160),height=options.length*36+12;
  setPosition({left:Math.min(rect.left,window.innerWidth-width-8),top:rect.bottom+height+8>window.innerHeight?rect.top-height-6:rect.bottom+6,width});
  setActive(Math.max(0,selected));setOpen(true);
 }
 function choose(index:number){onChange(options[index].value);setOpen(false);trigger.current?.focus();}
 useEffect(()=>{
  if(!open)return;
  function outside(event:PointerEvent){if(!trigger.current?.contains(event.target as Node)&&!menu.current?.contains(event.target as Node))setOpen(false);}
  const close=()=>setOpen(false);
  document.addEventListener('pointerdown',outside);window.addEventListener('resize',close);
  return()=>{document.removeEventListener('pointerdown',outside);window.removeEventListener('resize',close);};
 },[open]);
 useEffect(()=>{if(disabled)setOpen(false);},[disabled]);
 return <>
  <button ref={trigger} type="button" role="combobox" aria-label={label} aria-expanded={open} aria-haspopup="listbox"
   aria-controls={open?id:undefined} aria-activedescendant={open?id+'-'+active:undefined} disabled={disabled}
   className={'theme-select-trigger'+(open?' is-open':'')} onClick={()=>open?setOpen(false):show()}
   onKeyDown={event=>{
    if(event.key==='Escape'){event.stopPropagation();setOpen(false);return;}
    if(event.key==='Tab'){setOpen(false);return;}
    if(['ArrowDown','ArrowUp','Home','End','Enter',' '].includes(event.key)){
     event.preventDefault();
     if(!open){show();return;}
     if(event.key==='Enter'||event.key===' '){choose(active);return;}
     setActive(index=>event.key==='Home'?0:event.key==='End'?options.length-1:(index+(event.key==='ArrowDown'?1:-1)+options.length)%options.length);
    }
   }}><span>{options[selected]?.label||value}</span><ChevronDown size={15}/></button>
  {open&&createPortal(<div ref={menu} id={id} role="listbox" aria-label={label} className="theme-select-menu" style={position}>
   {options.map((option,index)=><div id={id+'-'+index} key={option.value} role="option" aria-selected={option.value===value}
    className={'theme-select-option'+(index===active?' is-active':'')+(option.value===value?' is-selected':'')}
    onPointerMove={()=>setActive(index)} onPointerDown={event=>event.preventDefault()} onClick={()=>choose(index)}>
    <span>{option.label}</span>{option.value===value&&<Check size={15}/>}</div>)}
  </div>,document.body)}
 </>;
}
