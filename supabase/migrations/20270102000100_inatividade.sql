begin;
create or replace function public.laca_finalizar() returns trigger language plpgsql set search_path='' as $$
begin
  if new.estado #>> '{atendimento,status}' in ('resolvida','encerrada','inativa')
     and new.estado is distinct from old.estado then
    insert into public.laca_conversas_finalizadas(estado) values(new.estado);
  end if;
  return new;
end; $$;

create table public.laca_prazos (
 id int primary key check(id=1), ativo boolean not null, aviso int not null check(aviso between 1 and 720),
 espera int not null check(espera between 1 and 120), manual boolean not null,
 autor text not null, alterado_em timestamptz not null default now()
);
alter table public.laca_prazos enable row level security;
revoke all on public.laca_prazos from public, anon, authenticated;
grant select,update on public.laca_prazos to service_role;
insert into public.laca_prazos values(1,true,15,5,true,'LACA',now());

create view public.laca_inativas with (security_invoker=true) as
select s.id,s.revisao,s.estado
from public.laca_chatbot_sessoes s cross join public.laca_prazos p
where p.ativo and s.ocupado_ate<=now() and s.estado #>> '{atendimento,status}'='laura'
and s.estado->>'etapa_aviso' in ('avisar','encerrar')
and (s.estado->>'desde_aviso')::timestamptz >= p.alterado_em
and (s.estado->>'desde_aviso')::timestamptz <= now()-make_interval(mins=>case
 when s.estado->>'etapa_aviso'='avisar' then p.aviso else (s.estado->>'espera_aviso')::int end);
revoke all on public.laca_inativas from public,anon,authenticated;
grant select on public.laca_inativas to service_role;

select cron.schedule('laca-inatividade','* * * * *',$job$
  select net.http_post(
    url := c.alvo || '?inatividade=true',
    headers := jsonb_build_object('X-Zenvia-Agendamento-Key',c.chave),
    body := '{}'::jsonb, timeout_milliseconds := 60000)
  from (select max(decrypted_secret) filter(where name='zenvia_agendamento_url') as alvo,
               max(decrypted_secret) filter(where name='zenvia_agendamento_chave') as chave
        from vault.decrypted_secrets where name in ('zenvia_agendamento_url','zenvia_agendamento_chave')) c
  where c.alvo like 'https://%/zenvia/cobranca-manual/agendamentos/processar'
    and length(c.chave)>=32 and exists(select 1 from public.laca_inativas);
$job$);
commit;
