-- Permite ao usuário de escrita editar os artistas dos vinis (tabela lp_artista).
-- A tabela pessoa já tem INSERT e o id já é gerado pelo mesmo sequence usado pelos autores (migração 007).
--
-- Pode ser reaplicada. O GRANT só roda se o papel catalogo_escrita existir.

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'catalogo_escrita') THEN
        GRANT SELECT, INSERT, DELETE ON lp_artista TO catalogo_escrita;
    END IF;
END
$$;
