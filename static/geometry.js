// Mapeia posições da tela para a imagem exibida sem depender da resolução do arquivo.
function normalizedPoint(clientX, clientY, rect) {
    if (!(rect.width > 0 && rect.height > 0)) throw new Error('Quadro sem dimensões');
    return [Math.max(0, Math.min(1, (clientX-rect.left)/rect.width)),
            Math.max(0, Math.min(1, (clientY-rect.top)/rect.height))];
}
if (typeof module !== 'undefined') module.exports={normalizedPoint};
