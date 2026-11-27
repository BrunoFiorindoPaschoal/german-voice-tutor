-- Caminho de arquivo no banco passa a ser RELATIVO à raiz do repo.
--
-- `data/tutor.db` é versionado e roda em duas máquinas, com o repo em
-- `C:\Users\bhfpa\Desktop\Bruno\Tutor` numa e `C:\Users\Bruno\Desktop\Bruno\Tutor`
-- na outra. `sessions.audio_path`, `sessions.transcript_path` e
-- `asr_transcripts.audio_path` guardavam caminho ABSOLUTO, então todo pull
-- vindo da outra máquina quebrava `tutor eval` (`evaluator/runner._audio` faz
-- `.exists()`) até alguém reescrever o prefixo à mão — o que
-- `scripts/_fix_paths_maquina_nova.py` fazia num sentido só.
--
-- Daqui em diante quem grava usa `config.caminho_para_banco` (relativo a ROOT,
-- com `/`) e quem lê usa `config.caminho_do_banco` (aceita relativo E
-- absoluto — linha que ficar absoluta continua legível).
--
-- Esta migration converte as linhas existentes. Critério: caminho absoluto
-- (`X:\...`) que contém `\Tutor\data\` — tudo o que o projeto grava mora em
-- `data/`. O que não casa fica intocado (e continua funcionando, absoluto).
-- Independe de em qual máquina roda: não conhece prefixo nenhum.

UPDATE sessions
   SET audio_path = replace(substr(audio_path,
                                   instr(audio_path, '\Tutor\data\') + 7),
                            '\', '/')
 WHERE audio_path LIKE '_:\%' AND instr(audio_path, '\Tutor\data\') > 0;

UPDATE sessions
   SET transcript_path = replace(substr(transcript_path,
                                        instr(transcript_path, '\Tutor\data\') + 7),
                                 '\', '/')
 WHERE transcript_path LIKE '_:\%' AND instr(transcript_path, '\Tutor\data\') > 0;

UPDATE asr_transcripts
   SET audio_path = replace(substr(audio_path,
                                   instr(audio_path, '\Tutor\data\') + 7),
                            '\', '/')
 WHERE audio_path LIKE '_:\%' AND instr(audio_path, '\Tutor\data\') > 0;
