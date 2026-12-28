import {useEffect,useState,type ReactNode} from "react";
import {Mail,ArrowRight} from "lucide-react";
import {MinhaSenha} from "@/components/MinhaSenha";
import {supabase,retornoDeSenha,erroDeLink} from "@/integrations/supabase/client";
import {Contexto,base,apiFetch,sair,type Perfil} from "./acesso";
import {Button} from "@/components/ui/button";
import {Input} from "@/components/ui/input";

export default function Entrada({children}:{children:ReactNode}){
  const [definirSenha,setDefinirSenha]=useState(false);
  const [perfil,setPerfil]=useState<Perfil>();
  const [obrigatoria,setObrigatoria]=useState(false);
  const [email,setEmail]=useState("");
  const [logado,setLogado]=useState(false);
  const [aviso,setAviso]=useState("");
  const [busy,setBusy]=useState(true);
  useEffect(()=>{
    let id="";
    async function carregar(){
      try{
        const {data:{session}}=await supabase.auth.getSession();
        if(!session) {
          if(erroDeLink || retornoDeSenha() || new URLSearchParams(location.search).has("code"))
            setAviso("Não foi possível validar o link. Solicite uma senha provisória ao administrador.");
          return;
        }
        setDefinirSenha(retornoDeSenha());
        id=session.user.id;
        setLogado(true);
        const res=await apiFetch(base+"/equipe/eu");
        if(!res.ok) {
          const erro=await res.json().catch(()=>null);
          throw Error(typeof erro?.detail==="string"?erro.detail:"Não foi possível verificar seu acesso.");
        }
        const dados=await res.json();
        if(dados.id===id){setObrigatoria(!!dados.trocar_senha);setPerfil(dados)}
      }catch(e){setAviso(e instanceof Error?e.message:"Confira a conexão.")}
      finally{setBusy(false)}
    }
    void carregar();
    const {data}=supabase.auth.onAuthStateChange((event,session)=>{
      if(event==="SIGNED_OUT" || (event==="SIGNED_IN" && session && id && id!==session.user.id)) location.replace(location.pathname);
    });
    return ()=>data.subscription.unsubscribe();
  },[]);
  if(perfil && obrigatoria) return <Contexto.Provider value={perfil}><MinhaSenha obrigatoria fechar={sair}/></Contexto.Provider>;
  if(perfil) return <Contexto.Provider value={perfil}>{children}{definirSenha&&<MinhaSenha fechar={()=>setDefinirSenha(false)}/>}</Contexto.Provider>;
  return <main className="grid min-h-screen place-items-center bg-background p-5">
    <form className="w-full max-w-md space-y-5 rounded-2xl border-t-4 border-primary bg-card p-8 shadow-xl" onSubmit={async e=>{
      e.preventDefault();
      const dados = new FormData(e.currentTarget);
      setBusy(true);
      setAviso("");
      try{
        const {error}=await supabase.auth.signInWithPassword({
          email:email.trim().toLowerCase(),password:String(dados.get("senha"))
        });
        if(error)setAviso("Confira o e-mail e a senha. Se necessário, solicite uma senha provisória ao administrador.");
        else location.reload();
      }catch{setAviso("Não foi possível conectar. Tente novamente.")}
      finally{setBusy(false)}
    }}>
      <div className="text-xs font-bold tracking-[.22em] text-primary">LACA / FINANCEIRO</div>
      <h1 className="text-3xl font-bold">{logado?"Acesso da equipe":"Entrar no painel"}</h1>
      {!logado && <><label className="block text-sm font-medium"><Mail className="mr-2 inline size-4"/>E-mail cadastrado
        <Input className="mt-2" type="email" autoComplete="username" placeholder="voce@empresa.com.br" required value={email} onChange={e=>setEmail(e.target.value)}/></label>
        <label className="block text-sm font-medium">Senha
          <Input className="mt-2" name="senha" type="password" autoComplete="current-password" required/>
        </label>
        <Button className="w-full" disabled={busy}>{busy?"Aguarde…":"Entrar"}<ArrowRight className="ml-2 size-4"/></Button></>}
      <p role="status" className="text-sm text-muted-foreground">{aviso || (logado?"Verificando permissões…":"Primeiro acesso ou esqueceu a senha? Peça uma senha provisória ao administrador e use-a acima.")}</p>
      {logado && !busy && <Button type="button" onClick={sair}>Trocar de conta</Button>}
    </form>
  </main>
}
