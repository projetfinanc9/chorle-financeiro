begin;
create table public.laca_cota (
 id int primary key check(id=1), limite int not null check(limite between 1 and 1000),
 bloquear boolean not null, autor text not null default 'LACA'
);
insert into public.laca_cota(id,limite,bloquear) values(1,400,false);
create table public.laca_consumo (
 dia date not null, turno text not null, origem text not null, quantidade int not null,
 primary key(dia,turno,origem)
);
alter table public.laca_consumo enable row level security;
alter table public.laca_cota enable row level security;
create function public.laca_contar(p_origem text) returns boolean
language plpgsql security invoker set search_path = public, pg_temp as $$
declare
 momento timestamp := now() at time zone 'America/Sao_Paulo';
 cfg public.laca_cota;
begin
 select * into strict cfg from public.laca_cota where id=1 for update;
 if cfg.bloquear and p_origem in ('inadimplencia','cobranca') and
 (select coalesce(sum(quantidade),0) from public.laca_consumo where dia=momento::date)>=cfg.limite then
 return false;
 end if;
 insert into public.laca_consumo(dia,turno,origem,quantidade)
 values(momento::date,case when extract(hour from momento)<12 then 'manha' else 'tarde' end,p_origem,1)
 on conflict(dia,turno,origem) do update set quantidade=laca_consumo.quantidade+1;
 return true;
end; $$;
revoke all on public.laca_consumo,public.laca_cota from public,anon,authenticated;
revoke all on function public.laca_contar(text) from public,anon,authenticated;
grant select,insert,update on public.laca_consumo,public.laca_cota to service_role;
grant execute on function public.laca_contar(text) to service_role;
commit;
