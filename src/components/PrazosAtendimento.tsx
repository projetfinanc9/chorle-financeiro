import {useEffect,useState} from "react";
import {Timer} from "lucide-react";
import {apiFetch,base} from "@/acesso";
import {Button} from "@/components/ui/button";
import {Card} from "@/components/ui/card";
import {Input} from "@/components/ui/input";

type Prazos={ativo:boolean;manual:boolean;aviso:number;espera:number};

export function PrazosAtendimento(){
  const [dados,setDados]=useState<Prazos>();
  const [ocupado,setOcupado]=useState(false);
  const [aviso,setAviso]=useState("");
  async function consultar(novo?:Prazos){
    setOcupado(true);
    setAviso("");
    try{
      const r=await apiFetch(base+"/assistentes/prazos",novo?{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(novo)
      }:{});
      if(!r.ok)throw Error();
      const {ativo,manual,aviso,espera}=await r.json();
      setDados({ativo,manual,aviso,espera});
      if(novo)setAviso("Prazos salvos para todas as assistentes.");
    }catch{
      setAviso("Não foi possível confirmar os prazos. Atualize e tente novamente.");
    }finally{setOcupado(false)}
  }
  useEffect(()=>{void consultar()},[]);
  return <Card className="space-y-4 p-5">
    <h2 className="flex items-center gap-2 text-lg font-semibold"><Timer size={19}/> Encerramento de atendimento</h2>
    <p className="text-sm text-muted-foreground">Vale para todos os canais. A contagem reinicia quando o cliente responde. A fila do Financeiro e os atendimentos humanos ficam fora da contagem.</p>
    {dados&&<form onSubmit={e=>{e.preventDefault();void consultar(dados)}}>
      <fieldset disabled={ocupado} className="space-y-4 text-sm">
        <label className="flex items-center gap-2"><input type="checkbox" checked={dados.ativo} onChange={e=>setDados({...dados,ativo:e.target.checked})}/> Avisar e encerrar por inatividade da conversa com a assistente</label>
        {dados.ativo&&<div className="space-y-3 rounded-lg bg-muted p-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <label>Minutos até o aviso<Input className="mt-1 bg-background" type="number" min={1} max={720} required value={dados.aviso||""} onChange={e=>setDados({...dados,aviso:Number(e.target.value)})}/></label>
            <label>Minutos após o aviso<Input className="mt-1 bg-background" type="number" min={1} max={120} required value={dados.espera||""} onChange={e=>setDados({...dados,espera:Number(e.target.value)})}/></label>
          </div>
          <p>Encerramento após cerca de <strong>{dados.aviso+dados.espera} minutos</strong> sem resposta. Quem já recebeu o aviso mantém o prazo informado.</p>
        </div>}
        <label className="flex items-center gap-2"><input type="checkbox" checked={dados.manual} onChange={e=>setDados({...dados,manual:e.target.checked})}/> Enviar despedida quando o atendente encerrar a conversa</label>
        <Button disabled={ocupado}>Salvar configurações de encerramento</Button>
      </fieldset>
    </form>}
    {aviso&&<p role="status" className="text-sm">{aviso}</p>}
    {!dados&&!ocupado&&<Button variant="outline" onClick={()=>void consultar()}>Tentar novamente</Button>}
  </Card>;
}
