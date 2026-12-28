import {useEffect,useState} from "react";
import {apiFetch,base,areas,usePerfil,type Area,type Perfil} from "@/acesso";
import {Button} from "@/components/ui/button";
import {Input} from "@/components/ui/input";
import {Link} from "react-router-dom";
import {Dialog,DialogContent,DialogTitle,DialogDescription} from "@/components/ui/dialog";
import {KeyRound,RefreshCw} from "lucide-react";

type Conta=Perfil & {nome?:string;trocar_senha?:boolean;ultimo_login?:string|null};

export default function Equipe(){
  const eu=usePerfil();
  const [lista,setLista]=useState<Conta[]>([]);
  const [email,setEmail]=useState("");
  const [nome,setNome]=useState("");
  const [novo,setNovo]=useState("");
  const [itens,setItens]=useState<Area[]>([]);
  const [msg,setMsg]=useState("");
  const [busy,setBusy]=useState(false);
  const [pronto,setPronto]=useState(false);
  const editar=lista.find(p=>p.email===email.trim().toLowerCase());
  const proprio=editar?.id===eu.id;
  const [senha,setSenha]=useState<{email:string;provisoria:string}>();
  const [mostrar,setMostrar]=useState(false);
  useEffect(()=>{
    if(!senha)return;
    const timer=window.setTimeout(()=>setSenha(undefined),120000);
    const limpar=()=>setSenha(undefined);
    window.addEventListener("pagehide",limpar);
    return ()=>{clearTimeout(timer);window.removeEventListener("pagehide",limpar)};
  },[senha]);
  function escolher(endereco:string){
    if(!endereco||lista.some(p=>p.email===endereco.trim().toLowerCase()))setNome("");
    setEmail(endereco);setNovo("");setMsg("");
    setItens(lista.find(p=>p.email===endereco.trim().toLowerCase())?.permissoes||[]);
  }
  async function listar(){
    setPronto(false);
    try{
      const r=await apiFetch(base+"/equipe");
      if(!r.ok)throw Error();
      setLista(await r.json());setPronto(true);
    }catch{setMsg("Não foi possível carregar a equipe. Atualize a lista.")}
  }
  useEffect(()=>{void listar()},[]);
  async function salvar(rota:string,corpo:object){
    setBusy(true);setMsg("");
    try{
      const r=await apiFetch(base+"/equipe"+rota,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(corpo)});
      const dados=await r.json();
      if(!r.ok){setMsg(typeof dados.detail==="string"?dados.detail:"Confira o cadastro e tente novamente.");return}
      if(dados.provisoria){setMostrar(false);setSenha({email:dados.email,provisoria:dados.provisoria})}
      setNome("");escolher("");setMsg(dados.aviso||"Acesso atualizado.");await listar();
    }catch{setMsg("Não foi possível confirmar a operação. Atualize a equipe antes de repetir.")}
    finally{setBusy(false)}
  }
  return <section className="mx-auto max-w-6xl space-y-5 p-5 md:p-9">
    <Link to="/settings" className="text-sm text-muted-foreground">← Configurações</Link>
    <h1 className="text-3xl font-bold">Usuários e permissões</h1>
    <Dialog open={!!senha} onOpenChange={aberto=>{if(!aberto)setSenha(undefined)}}>
      <DialogContent>
        <DialogTitle>Senha provisória</DialogTitle>
        <DialogDescription className="break-all">{senha?.email}</DialogDescription>
        <p className="text-sm">Válida por 24 horas. Entregue a senha em particular após confirmar a identidade do funcionário. Nenhum e-mail será enviado.</p>
        <div className="rounded-lg bg-muted p-4 text-center font-mono select-all break-all">{mostrar?senha?.provisoria:"••••••••••••"}</div>
        <Button variant="outline" onClick={()=>setMostrar(!mostrar)}>{mostrar?"Ocultar":"Mostrar senha"}</Button>
        <p className="text-sm text-muted-foreground">Esta janela fecha em 2 minutos. Depois de fechar, só será possível gerar outra senha.</p>
        <Button onClick={()=>setSenha(undefined)}>Fechar</Button>
      </DialogContent>
    </Dialog>
    {msg&&<p role="status" className="rounded-lg bg-accent p-4 text-sm text-accent-foreground">{msg}</p>}
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <div className="space-y-4">
        <form className="space-y-4 rounded-xl border bg-card p-6" onSubmit={e=>{
          e.preventDefault();
          if(editar&&!itens.length&&!confirm("Suspender o acesso de "+email+"?"))return;
          void salvar("",{id:editar?.id??null,email,nome:editar?"":nome.trim(),permissoes:itens});
        }}>
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">{editar?"Editar acesso":"Criar usuário"}</h2>
            {editar&&<Button type="button" variant="outline" size="sm" disabled={busy} onClick={()=>escolher("")}>Novo usuário</Button>}
          </div>
          <Input type="email" aria-label="E-mail" required readOnly={!!editar} disabled={busy||!pronto} placeholder="E-mail do funcionário" value={email} onChange={e=>escolher(e.target.value)}/>
          {!editar&&<Input aria-label="Nome do funcionário" placeholder="Nome do funcionário" maxLength={100} required pattern=".*\S.*" value={nome} disabled={busy||!pronto} onChange={e=>setNome(e.target.value)}/>}
          {(Object.keys(areas) as Area[]).map(a=><label key={a} className="flex items-center gap-3 text-sm">
            <input type="checkbox" className="size-4 accent-primary" disabled={busy||proprio||(a!=="admin"&&itens.includes("admin"))} checked={itens.includes(a)||itens.includes("admin")} onChange={e=>setItens(e.target.checked?[...itens,a]:itens.filter(x=>x!==a))}/>{areas[a]}</label>)}
          <Button disabled={!pronto||busy||proprio||(!editar&&!itens.length)}>{editar?itens.length?editar.permissoes.length?"Salvar alterações":"Reativar e gerar senha":"Suspender acesso":"Criar e gerar senha provisória"}</Button>
        </form>
        {editar&&!proprio&&<div className="space-y-4 rounded-xl border bg-card p-6">
          <h2 className="font-semibold">Senha e e-mail</h2>
          {!editar.permissoes.length?<p>Acesso suspenso.</p>:
            <Button variant="outline" disabled={busy||!pronto} onClick={()=>{
              if(confirm("Substituir a senha atual de "+editar.email+" por uma provisória?"))
                void salvar("/"+editar.id+"/provisoria",{});
            }}><KeyRound size={16}/>Redefinir senha provisória</Button>}
          <form className="space-y-3 border-t pt-4" onSubmit={e=>{
            e.preventDefault();
            if(confirm("Transferir as permissões salvas de "+editar.email+" para "+novo+"? O endereço anterior perderá acesso ao LACA."))
              void salvar("/"+editar.id+"/email",{email:novo});
          }}>
            <label className="text-sm font-medium">Novo e-mail<Input type="email" required value={novo} onChange={e=>setNovo(e.target.value)} disabled={busy}/></label>
            <p className="text-sm text-muted-foreground">A troca mantém as permissões salvas e encerra o acesso anterior ao painel. Para contas ativas, uma nova senha provisória aparecerá aqui.</p>
            <Button variant="outline" disabled={!pronto||busy||!novo.trim()||novo.trim().toLowerCase()===editar.email}>Alterar e-mail</Button>
          </form>
        </div>}
      </div>
      <div className="rounded-xl border bg-card p-5">
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">Equipe</h2>
          <Button variant="ghost" size="sm" disabled={busy} onClick={()=>{escolher("");void listar()}}><RefreshCw size={15}/> Atualizar</Button></div>
        {lista.map(p=><button key={p.id} disabled={busy||!pronto||p.id===eu.id} aria-pressed={editar?.id===p.id} className="block w-full space-y-2 rounded-lg border-t p-3 text-left text-sm hover:bg-muted aria-pressed:bg-accent" onClick={()=>escolher(p.email)}>
          <span className="block break-all font-semibold">{p.nome&&p.nome+" · "}{p.email}{p.id===eu.id?" (você)":""}</span>
          <span className="flex flex-wrap items-center gap-2 text-xs">
            <span className="rounded-full border bg-background px-2 py-1 font-medium">{!p.permissoes.length?"Suspenso":p.trocar_senha?"Troca de senha pendente":p.ultimo_login===undefined?"Login indisponível":p.ultimo_login?"Ativo":"Aguardando primeiro acesso"}</span>
            {p.ultimo_login&&<span>Último login em {new Date(p.ultimo_login).toLocaleString("pt-BR",{timeZone:"America/Sao_Paulo"})} (Brasília)</span>}
          </span>
          <span className="block text-muted-foreground">{p.permissoes.map(a=>areas[a]).join(" · ")}</span>
        </button>)}
      </div>
    </div>
  </section>
}
