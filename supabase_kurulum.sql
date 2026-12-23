-- Ayrıştır: hesap ve oyunlaştırma tabloları (Supabase → SQL Editor → New query → bu dosyayı yapıştır → Run)
-- Kişisel veri tutulmaz: takma ad, PIN'in tuzlu özeti (PBKDF2), isteğe bağlı fakülte.
-- Uygulama sunucu tarafında "service_role" anahtarıyla bağlanır; tarayıcıya hiçbir anahtar gitmez.
-- RLS açık ve hiç politika yok: dışarıdan (anon anahtarla) hiçbir satır okunamaz/yazılamaz.

create table if not exists public.kullanicilar (
  id          bigint generated always as identity primary key,
  nick        text not null unique check (char_length(nick) between 3 and 20),
  pin_hash    text not null,
  pin_salt    text not null,
  fakulte     text,
  tema        text not null default 'kampus',
  olusturma   timestamptz not null default now()
);
create unique index if not exists kullanicilar_nick_kucuk on public.kullanicilar (lower(nick));

create table if not exists public.atislar (
  id            bigint generated always as identity primary key,
  kullanici_id  bigint references public.kullanicilar(id) on delete cascade,  -- null: hesapsız atış
  sinif         text not null check (sinif in ('plastik','kagit_karton','cam','metal','diger')),
  guven         real,
  puan          int not null default 0,
  foto_hash     text,
  dusuk_guven   boolean not null default false,
  zaman         timestamptz not null default now()
);
create index if not exists atislar_kullanici on public.atislar (kullanici_id);

create table if not exists public.geri_bildirimler (
  id            bigint generated always as identity primary key,
  kullanici_id  bigint references public.kullanicilar(id) on delete cascade,
  tahmin        text not null,
  guven         real,
  dogru         boolean not null,
  gercek        text,
  foto_yolu     text,           -- yalnızca kullanıcı izin verdiyse
  zaman         timestamptz not null default now()
);

alter table public.kullanicilar     enable row level security;
alter table public.atislar          enable row level security;
alter table public.geri_bildirimler enable row level security;

-- Kampüs ormanı: toplam atık, fakülte sıralaması, ilk 10 kullanıcı
create or replace function public.ayristir_topluluk()
returns json language sql stable security definer set search_path = public as $$
  select json_build_object(
    -- foto_hash 't...' ile başlayan kayıtlar "atığı tanıtma" puanıdır; kutuya atılan atık sayısına girmez
    'toplam', (select count(*) from atislar where coalesce(foto_hash, '') not like 't%'),
    'fakulteler', (select coalesce(json_agg(t), '[]'::json) from (
        select k.fakulte, sum(a.puan)::int as puan,
               count(*) filter (where coalesce(a.foto_hash, '') not like 't%')::int as adet, count(distinct k.id)::int as kisi
        from atislar a join kullanicilar k on k.id = a.kullanici_id
        where k.fakulte is not null and k.fakulte <> ''
        group by k.fakulte order by puan desc) t),
    'liderler', (select coalesce(json_agg(t), '[]'::json) from (
        select k.nick, k.fakulte, sum(a.puan)::int as puan
        from atislar a join kullanicilar k on k.id = a.kullanici_id
        group by k.id, k.nick, k.fakulte order by puan desc limit 10) t)
  );
$$;
revoke execute on function public.ayristir_topluluk() from public, anon, authenticated;
grant execute on function public.ayristir_topluluk() to service_role;

-- "Yanlış" denen ve izin verilen fotoğraflar için gizli depolama kovası
insert into storage.buckets (id, name, public)
values ('geri-bildirim', 'geri-bildirim', false)
on conflict (id) do nothing;
