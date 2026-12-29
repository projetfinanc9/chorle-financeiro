begin;
create table public.laca_audios (
 id uuid primary key, mime text not null, conteudo text not null,
 expira_em timestamptz not null default (now()+interval '30 days')
);
create index laca_audios_validade on public.laca_audios(expira_em);
alter table public.laca_audios enable row level security;
revoke all on public.laca_audios from public,anon,authenticated,service_role;
grant select,insert on public.laca_audios to service_role;
alter table public.zenvia_respostas_manuais add column audio_id uuid;
grant update(texto,audio_id) on public.zenvia_respostas_manuais to service_role;
create index respostas_com_audio on public.zenvia_respostas_manuais(audio_id) where audio_id is not null;
select cron.schedule('laca-limpar-audios','17 * * * *',
  'delete from public.laca_audios where expira_em<=now()');
commit;
