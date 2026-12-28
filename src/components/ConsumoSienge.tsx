import {useEffect,useState} from "react";
import {apiFetch,base} from "@/acesso";
import {Button} from "@/components/ui/button";
import {Card} from "@/components/ui/card";
import {Input} from "@/components/ui/input";
import {Gauge,RefreshCw} from "lucide-react";

type Uso={dia:string;limite:number;bloquear:boolean;itens:{turno:string;origem:string;quantidade:number}[]};
export default function ConsumoSienge(){
  const [clientes,setClientes]=useState(0);
  const previsao=clientes+Math.ceil(clientes/5);
  const [uso,setUso]=useState<Uso>();
  const [limite,setLimite]=useState("");
  const [trava,setTrava]=useState(false);
  const [busy,setBusy]=useState(false);
  const [msg,setMsg]=useState("");
  async function consultar(ajuste?:{limite:number;bloquear:boolean}){
    setBusy(true);setMsg("");
    try{
      const r=await apiFetch(base+"/consumo-sienge",ajuste?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(ajuste)}:{});
      if(!r.ok)throw Error();
      const dados:Uso=await r.json();
      setUso(dados);setLimite(String(dados.limite));setTrava(dados.bloquear);
      if(ajuste)setMsg("Limite do LACA atualizado.");
    }catch{setMsg("Não foi possível confirmar o consumo ou o limite. Atualize os dados.")}
    finally{setBusy(false)}
  }
  useEffect(()=>{void consultar()},[]);
  const soma=(turno?:string,origem?:string)=>uso?.itens.reduce((s,x)=>s+((!turno||turno===x.turno)&&(!origem||origem===x.origem)?x.quantidade:0),0)??0;
  return <Card className="space-y-5 p-5">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="flex items-center gap-2 text-lg font-semibold"><Gauge/> Consumo da API do Sienge</h2>
      <Button disabled={busy} variant="outline" onClick={()=>consultar()}><RefreshCw size={16}/> Atualizar</Button>
    </div>
    {msg&&<p role="status">{msg}</p>}
    {uso&&<>
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="space-y-3">
          <p className="text-sm text-muted-foreground">{uso.dia.split("-").reverse().join("/")} · Horário de Brasília</p>
          <p><strong className="text-3xl">{soma()}</strong> / {uso.limite} requisições do LACA</p>
          <div className="h-3 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{width:Math.min(100,soma()*100/uso.limite)+"%"}}/></div>
          <p>{soma()>=uso.limite?"Referência atingida":(uso.limite-soma())+" até a referência"} · {uso.bloquear?"Limite de envios ativo":"Apenas monitoramento"}</p>
          <div className="overflow-auto"><table className="w-full text-right text-sm">
            <thead><tr>{["Período","Inadimplência","Lembretes","Outros","Total"].map(t=><th key={t} className="p-1 first:text-left">{t}</th>)}</tr></thead>
            <tbody>{["manha","tarde"].map(t=><tr className="border-t" key={t}><td className="py-2 text-left">{t==="manha"?"Manhã":"Após 12h"}</td>
              {["inadimplencia","cobranca","outros",""].map(k=><td key={k} className="p-1">{soma(t,k)}</td>)}</tr>)}</tbody>
          </table></div>
        </section>
        <form className="space-y-3" onSubmit={e=>{
          e.preventDefault();
          if(trava&&!confirm("Ao atingir o limite, os lotes poderão parar parcialmente. Conferir e salvar?"))return;
          void consultar({limite:Number(limite),bloquear:trava});
        }}>
          <label className="block font-medium">Referência diária do LACA<Input required min={1} max={1000} type="number" value={limite} onChange={e=>setLimite(e.target.value)}/></label>
          <label className="flex gap-2"><input type="checkbox" checked={trava} onChange={e=>setTrava(e.target.checked)}/> Pausar envios ao atingir o limite</label>
          <p className="text-sm text-muted-foreground">A trava interrompe novas consultas dos lotes manuais e agendados. Consultas avulsas e atendimentos continuam. Confira o histórico antes de retomar um lote parcial.</p>
          <Button disabled={busy}>Salvar ajustes</Button>
        </form>
      </div>
      <div className="flex flex-wrap items-end gap-4 rounded-lg bg-muted p-4">
        <label>Simular envio manual · clientes<Input className="mt-1 bg-background" type="number" min={0} max={1000} value={clientes||""} placeholder="Ex. 93" onChange={e=>setClientes(Math.max(0,Math.min(1000,Math.floor(Number(e.target.value)))))}/></label>
        <p className="font-medium">+{previsao} previstas · {soma()+previsao} / {uso.limite} {soma()+previsao>uso.limite&&"· Acima da referência"}</p>
        <p className="w-full text-xs text-muted-foreground">Estimativa para inadimplência de uma empresa sem boletos, após a busca. Um cadastro por cliente e uma consulta por grupo de cinco. A simulação não altera a franquia.</p>
      </div>
      <p className="border-t pt-3 text-sm text-muted-foreground">Franquia compartilhada de 1.000 por dia. Contagem local das tentativas desde a ativação, incluindo erros. Outros inclui buscas, validações e atendimento. O uso de outras integrações é desconhecido. Atualizar este painel não consulta o Sienge.</p>
    </>}
  </Card>
}
