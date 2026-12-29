import {useEffect,useState} from "react";
import {Headphones} from "lucide-react";
import {apiFetch,base} from "@/acesso";
import {Button} from "@/components/ui/button";

export function AudioCliente({id}:{id:string}){
  const [abrir,setAbrir]=useState(false);
  const [url,setUrl]=useState("");
  const [erro,setErro]=useState("");
  useEffect(()=>{
    if(!abrir)return;
    const controle=new AbortController();
    let arquivo="";
    async function carregar(){
      try{
        const res=await apiFetch(base+"/zenvia/cobranca-manual/audios/"+encodeURIComponent(id),
          {signal:controle.signal,cache:"no-store"});
        if(!res.ok)throw Error(res.status===404?"Áudio expirado ou indisponível.":"Não foi possível abrir o áudio.");
        const blob=await res.blob();
        if(!controle.signal.aborted){
          arquivo=URL.createObjectURL(blob);
          setUrl(arquivo);
        }
      }catch(e){
        if(!controle.signal.aborted){
          setErro(e instanceof Error?e.message:"Falha ao carregar áudio.");
          setAbrir(false);
        }
      }
    }
    void carregar();
    return ()=>{controle.abort();if(arquivo)URL.revokeObjectURL(arquivo)};
  },[id,abrir]);
  return <div className="my-2 space-y-1">
    {url?<audio controls preload="metadata" src={url} aria-label="Áudio original do cliente"
      className="block w-full max-w-full" onError={()=>setErro("Este navegador não conseguiu reproduzir o áudio.")}/>:
      <Button type="button" size="sm" variant="outline" disabled={abrir} onClick={()=>{setErro("");setAbrir(true)}}>
        <Headphones className="mr-2 size-4"/>{abrir?"Carregando…":"Ouvir áudio"}
      </Button>}
    {erro&&<p className="text-xs" role="alert">{erro}</p>}
    <p className="text-xs text-muted-foreground">Confirme valores e datas por escrito antes de registrar compromissos.</p>
  </div>;
}
