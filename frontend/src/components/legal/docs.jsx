// Termos de Uso, Política de Privacidade e Aviso de Riscos.
// Os dados de quem opera o site vêm do backend (.env: LEGAL_*). Sem eles, aparece
// "não informado" em destaque, para o operador preencher antes de abrir ao público.
// Texto de referência: revise com um advogado antes de uso comercial.

function Who({ v, label }) {
  return v ? <strong>{v}</strong> : <span className="legal-missing" title="Configure no .env do servidor">{label || "não informado"}</span>;
}

function Contact({ info }) {
  return info?.email
    ? <a href={`mailto:${info.email}`}>{info.email}</a>
    : <span className="legal-missing">e-mail de contato não informado</span>;
}

export function Version({ doc, info }) {
  const v = info?.versoes?.[doc];
  return <p className="legal-version">Versão de {v ? v.split("-").reverse().join("/") : "—"}.</p>;
}

export function Termos({ info }) {
  return (
    <article className="legal-doc">
      <h3>Termos de Uso</h3>
      <Version doc="termos" info={info} />

      <h4>1. O que é a TraderIA</h4>
      <p>A TraderIA é uma ferramenta <strong>educacional</strong> de acompanhamento de mercados, análise automatizada por inteligência artificial e organização de carteiras.
        Quem opera este site é <Who v={info?.controlador} label="operador não informado" />{info?.documento && <> ({info.documento})</>}, contato <Contact info={info} />.</p>

      <h4>2. O que a TraderIA não é</h4>
      <ul>
        <li>Não é corretora, banco, gestora de recursos nem instituição autorizada pelo Banco Central.</li>
        <li>Não é consultoria de valores mobiliários (Resolução CVM 19/2021) e o conteúdo não é relatório de análise de analista credenciado (Resolução CVM 20/2021).</li>
        <li>Não executa ordens de compra ou venda, não recebe, não guarda e não movimenta dinheiro.</li>
        <li><strong>Nunca pedimos</strong> depósito, Pix, senha de banco ou de corretora, código de verificação ou dados de cartão. Se alguém pedir isso em nome da TraderIA, é golpe: não envie e avise pelo contato acima.</li>
      </ul>

      <h4>3. Conteúdo gerado por IA e dados de mercado</h4>
      <p>Leituras de mercado, notas e "melhores ativos" são produzidos automaticamente por modelos de IA a partir de dados públicos. Podem conter erros, atrasos ou informações incompletas.
        <strong> Não são recomendação de investimento</strong> e não consideram o seu perfil, seus objetivos ou sua situação financeira.
        Cotações e taxas vêm de fontes públicas (Banco Central, Yahoo Finance, jornais), com atraso e sem garantia de precisão.</p>

      <h4>4. Sua conta</h4>
      <p>As contas são criadas pelo operador. Guarde sua senha e não a compartilhe. É proibido: tentar acessar dados de outras pessoas ou áreas restritas, sobrecarregar ou atacar o sistema,
        extrair dados em massa de forma automatizada e usar a plataforma para enganar terceiros.</p>

      <h4>5. Suas carteiras</h4>
      <p>Você é responsável pelos dados que registra. Preço médio, resultados e rentabilidades são <strong>cálculos gerenciais</strong>: não substituem extratos da corretora nem a apuração do Imposto de Renda.
        Simulações e comparações com CDI, poupança e Ibovespa são hipotéticas e educacionais.</p>

      <h4>6. Disponibilidade</h4>
      <p>O serviço é oferecido como está e pode ficar fora do ar, mudar ou ser descontinuado. Faça cópias dos seus dados pela opção "Meus dados" quando quiser.</p>

      <h4>7. Responsabilidade</h4>
      <p>Decisões de investimento são suas. O operador não responde por perdas decorrentes de decisões tomadas com base no conteúdo da plataforma, nos limites permitidos pela lei.
        Nada aqui afasta direitos garantidos pelo Código de Defesa do Consumidor quando ele se aplicar.</p>

      <h4>8. Propriedade intelectual</h4>
      <p>O software e a marca TraderIA pertencem aos seus autores. Nomes de índices, jornais e empresas citados pertencem aos respectivos titulares e aparecem só como referência.</p>

      <h4>9. Encerramento</h4>
      <p>Você pode parar de usar e pedir a exclusão dos seus dados a qualquer momento. O operador pode suspender contas que violem estes termos.</p>

      <h4>10. Mudanças</h4>
      <p>Mudanças relevantes geram nova versão; o novo texto será mostrado e pedirá novo aceite antes de você continuar.</p>

      <h4>11. Lei aplicável</h4>
      <p>Valem as leis brasileiras. Fica eleito o foro do domicílio do usuário consumidor; nos demais casos, o foro de <Who v={info?.cidade} label="cidade não informada" />.</p>
    </article>
  );
}

export function Privacidade({ info }) {
  const ret = info?.retencao_historico_dias ? Math.round(info.retencao_historico_dias / 365) : 5;
  return (
    <article className="legal-doc">
      <h3>Política de Privacidade</h3>
      <Version doc="privacidade" info={info} />
      <p>Esta política explica, em linguagem simples, como a TraderIA trata dados pessoais, conforme a Lei Geral de Proteção de Dados (Lei 13.709/2018, LGPD).</p>

      <h4>1. Quem é o controlador</h4>
      <p>Controlador: <Who v={info?.controlador} label="operador não informado" />{info?.documento && <> ({info.documento})</>}.
        Encarregado pelo tratamento de dados (art. 41): <Who v={info?.encarregado} label="encarregado não informado" />, contato {info?.email_encarregado ? <a href={`mailto:${info.email_encarregado}`}>{info.email_encarregado}</a> : <span className="legal-missing">não informado</span>}.</p>

      <h4>2. Quais dados tratamos</h4>
      <table className="legal-table">
        <thead><tr><th>Dado</th><th>Para quê</th><th>Base legal (LGPD art. 7º)</th></tr></thead>
        <tbody>
          <tr><td>Nome de usuário; senha guardada só como resumo criptográfico (bcrypt)</td><td>Entrar na conta</td><td>Execução de contrato (V)</td></tr>
          <tr><td>Registros de acesso: IP, data e hora de logins e tentativas</td><td>Segurança e bloqueio de ataques</td><td>Obrigação legal (II, Marco Civil art. 15) e legítimo interesse (IX)</td></tr>
          <tr><td>Carteiras: operações, saldos, aplicações, aportes e proventos que você digita</td><td>Calcular posições, patrimônio e comparações</td><td>Execução de contrato (V)</td></tr>
          <tr><td>IAs que você cadastra: provedor, modelo e chave de API (guardada criptografada)</td><td>Usar a sua própria IA nas análises</td><td>Execução de contrato (V)</td></tr>
          <tr><td>Aceite dos termos: documento, versão e data</td><td>Provar o aceite</td><td>Exercício regular de direitos (VI)</td></tr>
          <tr><td>Histórico de alterações das carteiras</td><td>Permitir conferir e corrigir registros</td><td>Execução de contrato (V)</td></tr>
        </tbody>
      </table>
      <p><strong>Não coletamos</strong> CPF, endereço, telefone, dados bancários, senhas de corretora nem dados sensíveis. Não usamos seus dados para publicidade, criação de perfil comercial ou venda a terceiros.</p>
      <p><strong>No seu navegador</strong> ficam só o token de sessão e a preferência de tema (armazenamento local). Não usamos cookies de publicidade, rastreadores nem ferramentas de analytics. A fonte do site é servida pelo próprio site.</p>

      <h4>3. Com quem compartilhamos</h4>
      <ul>
        <li><strong>Os dados das suas carteiras não são enviados a nenhuma IA nem a terceiros.</strong></li>
        <li>As análises de IA usam apenas dados públicos de mercado e notícias, enviados pelo servidor a provedores de IA (como Groq, Mistral, Google, DeepSeek, OpenRouter e Anthropic) e a um modelo local. Esses pedidos não contêm seus dados pessoais.</li>
        <li>Se você cadastrar a sua própria IA, a sua chave é usada para chamar o provedor que você escolheu, com o mesmo tipo de pedido (dados de mercado). O uso dessa chave segue os termos do provedor.</li>
        <li>Cotações, taxas e notícias são buscadas pelo servidor no Banco Central, no Yahoo Finance e em jornais. Seu IP não é enviado a eles.</li>
        <li>Empresas de hospedagem e infraestrutura do operador processam os dados em nome dele. Autoridades podem receber dados mediante ordem legal.</li>
      </ul>

      <h4>4. Transferência internacional</h4>
      <p>Os provedores de IA e de cotações ficam fora do Brasil, mas recebem só dados de mercado. Se a hospedagem do site estiver fora do Brasil, a transferência dos dados da conta segue o art. 33 da LGPD.</p>

      <h4>5. Por quanto tempo guardamos</h4>
      <ul>
        <li>Conta, carteiras e IAs cadastradas: enquanto a conta existir, ou até você pedir a exclusão.</li>
        <li>Histórico de alterações das carteiras: até {ret} anos; depois é apagado automaticamente.</li>
        <li>Registros de acesso: 6 meses, como exige o Marco Civil da Internet (art. 15); depois são descartados.</li>
      </ul>

      <h4>6. Segurança</h4>
      <p>Usamos conexão HTTPS, senha guardada só como resumo criptográfico, chaves de API criptografadas, limite de tentativas de login e separação dos dados por usuário (art. 46).
        Se houver um incidente de segurança com risco relevante, avisaremos a ANPD e as pessoas afetadas (art. 48).</p>

      <h4>7. Seus direitos (art. 18)</h4>
      <p>Você pode: confirmar se tratamos seus dados; acessar e <strong>baixar uma cópia</strong> (portabilidade); corrigir dados; pedir anonimização, bloqueio ou eliminação de dados desnecessários;
        <strong> excluir seus dados</strong>; saber com quem compartilhamos; e revogar consentimentos, quando houver.</p>
      <p>Na área logada, em <strong>Privacidade e termos → Meus dados</strong>, você baixa uma cópia completa ou apaga seus dados na hora. Os registros de carteira você corrige na própria tela.
        Para os demais pedidos, escreva para <Contact info={info} />: respondemos em até 15 dias. Você também pode reclamar à Autoridade Nacional de Proteção de Dados (ANPD), em gov.br/anpd.</p>

      <h4>8. Crianças e adolescentes</h4>
      <p>A TraderIA trata de investimentos e não é destinada a menores de 18 anos.</p>

      <h4>9. Mudanças nesta política</h4>
      <p>Mudanças relevantes geram nova versão, mostrada na sua próxima entrada.</p>
    </article>
  );
}

export function Riscos() {
  return (
    <article className="legal-doc">
      <h3>Aviso de riscos</h3>
      <ul>
        <li><strong>Investir envolve risco de perda</strong>, inclusive do valor investido. Ações e índices podem cair muito em pouco tempo.</li>
        <li><strong>Rentabilidade passada não garante rentabilidade futura.</strong> Backtests, simulações e comparações usam dados históricos e premissas que podem não se repetir.</li>
        <li>As análises de IA podem errar e não conhecem a sua situação. Use-as como ponto de partida para estudar, não como ordem.</li>
        <li>CDB e poupança têm garantia do FGC dentro de limites e condições próprias (consulte fgc.org.br). A garantia não cobre ações nem perdas de mercado, e a curva de um CDB não é o preço de venda antecipada.</li>
        <li>CDI é uma taxa de referência, não um produto. Simulações "a X% do CDI" são hipotéticas.</li>
        <li>Antes de investir, avalie seu perfil e, se precisar, procure um profissional habilitado pela CVM ou pela ANBIMA.</li>
      </ul>
    </article>
  );
}
