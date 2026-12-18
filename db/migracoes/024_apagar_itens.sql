-- Exclusão de verdade: o botão de excluir apaga o registro do item (DELETE), em vez de marcar excluido.
-- Autores, gêneros e extras saem junto porque as tabelas filhas têm ON DELETE CASCADE.
--
-- Pode ser reaplicada. O GRANT só roda se o papel existir.
-- Os itens que já estão marcados como excluido continuam no banco até serem apagados à mão.

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'catalogo_escrita') THEN
        GRANT DELETE ON livro, gibi, lp_vinil, album_figurinha TO catalogo_escrita;
    END IF;
END
$$;
