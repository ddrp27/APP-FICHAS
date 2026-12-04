import React, { useState, useRef, useMemo } from 'react';
import axios from 'axios';
import {
  Plus, Trash2, CheckCircle,
  AlertCircle, Loader2, Image as ImageIcon,
  ChevronRight, ChevronLeft, Download,
  MousePointer2, Brush, Layout, Clock,
  Check, Search, Sparkles, Layers, X
} from 'lucide-react';
import { FICHAS_ESPECIALES_CONFIG } from '../config/fichasConfig';

const API_BASE = import.meta.env.DEV ? 'http://localhost:8000/api' : '/api';

export default function FichaEspecial({ tipo, opciones, onBack, onQueueTask, isLocal }) {
  const cfg = FICHAS_ESPECIALES_CONFIG[tipo];
  const isBordado = cfg.mode === 'HILOS';

  const [step, setStep] = useState(1);
  const [submitting, setSubmitting] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [message, setMessage] = useState(null);
  const [activeField, setActiveField] = useState(null);

  // Buscador de tela por nombre o código
  const [telaSearch, setTelaSearch] = useState('');
  const [showTelaDropdown, setShowTelaDropdown] = useState(false);

  const fileInputLupa = useRef(null);
  const fileInputMedidas = useRef(null);

  const procesosList = useMemo(() => {
    const list = opciones.procesos_por_tipo?.[tipo];
    return Array.isArray(list) && list.length > 0 ? list : [cfg.defaultProceso];
  }, [opciones, tipo, cfg.defaultProceso]);

  const piezasList = useMemo(() => {
    const list = opciones.pieza_especial;
    return Array.isArray(list) && list.length > 0 ? list : (opciones.pieza || []);
  }, [opciones]);

  const rutasList = useMemo(() => {
    const list = opciones.ruta_proceso_externo;
    return Array.isArray(list) && list.length > 0
      ? list
      : ['ANTES DE CONFECCIÓN', 'DESPUES DE CONFECCIÓN'];
  }, [opciones]);

  const hilosList = useMemo(() => {
    const list = opciones.hilos_bordado;
    return Array.isArray(list) && list.length > 0 ? list : ['POLIESTER', 'LUREX'];
  }, [opciones]);

  const catalogoTelas = useMemo(() => {
    return opciones.telas_por_tipo?.[tipo] || [];
  }, [opciones, tipo]);

  const insumosCatalogo = useMemo(() => {
    return opciones.insumos_catalogo || [];
  }, [opciones]);

  const [formData, setFormData] = useState({
    marca: '',
    dis_grafico: '',
    dis_moda: '',
    campana: '',
    anio: new Date().getFullYear().toString(),
    linea: '',
    proceso: cfg.defaultProceso,
    referencia: '',
    codigo_tela: '',
    tela_base: '',
    tipo_base: '',
    pieza: '',
    fecha_ficha: new Date().toISOString().split('T')[0],
    ruta_proceso_externo: '',
    ancho_cm: '',
    alto_cm: '',
    nombre_insumo: '',
    puntadas: '',
    ubicacion: '',
    observaciones: '',
    costo: '',
    output_folder: ''
  });

  const [items, setItems] = useState([{ ...cfg.emptyRow }]);
  const [images, setImages] = useState({
    img_foto_lupa: null,
    img_medidas_ubicacion: null
  });

  const filteredTelas = useMemo(() => {
    const q = telaSearch.trim().toLowerCase();
    if (!q) return catalogoTelas.slice(0, 40);
    return catalogoTelas
      .filter(t =>
        (t.nombre && t.nombre.toLowerCase().includes(q)) ||
        (t.codigo && t.codigo.toLowerCase().includes(q))
      )
      .slice(0, 40);
  }, [catalogoTelas, telaSearch]);

  // Cálculo estimado en vivo de costo para Bordado (replica =IF(A24="LUREX", B22*0.55, B22*0.45))
  const costoEstimadoBordado = useMemo(() => {
    if (!isBordado) return null;
    const pun = parseFloat(String(formData.puntadas || '').replace(',', '.'));
    if (Number.isNaN(pun) || pun <= 0) return null;
    const primerHilo = (items[0]?.hilo || '').toUpperCase();
    const tarifa = primerHilo === 'LUREX' ? 0.55 : 0.45;
    return {
      valor: Math.round(pun * tarifa),
      tarifa,
      hilo: primerHilo || 'POLIESTER'
    };
  }, [isBordado, formData.puntadas, items]);

  const handleInputChange = (e) => {
    const { name, value } = e.target;
    setFormData(prev => ({ ...prev, [name]: value }));
  };

  const handleSelectTela = (telaObj) => {
    setFormData(prev => ({
      ...prev,
      codigo_tela: telaObj.codigo || '',
      tela_base: telaObj.nombre || '',
      tipo_base: telaObj.clasificacion || ''
    }));
    setTelaSearch(telaObj.nombre || '');
    setShowTelaDropdown(false);
  };

  const handleSelectInsumo = (insumoObj) => {
    setFormData(prev => ({
      ...prev,
      nombre_insumo: insumoObj.codigo || insumoObj.material || ''
    }));
    // Si la primera fila está vacía, autocompletar material y color
    setItems(prev => {
      if (prev.length > 0 && !prev[0].material && !prev[0].color) {
        const next = [...prev];
        next[0] = {
          ...next[0],
          material: insumoObj.material || '',
          color: insumoObj.color || ''
        };
        return next;
      }
      return prev;
    });
  };

  const handlePaste = (e, field) => {
    const itemsClip = (e.clipboardData || e.originalEvent.clipboardData).items;
    for (let i = 0; i < itemsClip.length; i++) {
      if (itemsClip[i].type.indexOf('image') !== -1) {
        const blob = itemsClip[i].getAsFile();
        if (blob) {
          const reader = new FileReader();
          reader.onloadend = () => {
            setImages(prev => ({ ...prev, [field]: reader.result }));
          };
          reader.readAsDataURL(blob);
        }
      }
    }
  };

  const handleFileChange = (e, field) => {
    const file = e.target.files[0];
    if (file) {
      const reader = new FileReader();
      reader.onloadend = () => {
        setImages(prev => ({ ...prev, [field]: reader.result }));
      };
      reader.readAsDataURL(file);
    }
  };

  const handleAddRow = () => {
    if (items.length >= cfg.maxRows) return;
    setItems(prev => [...prev, { ...cfg.emptyRow }]);
  };

  const handleUpdateRow = (idx, field, val) => {
    setItems(prev => {
      const next = [...prev];
      next[idx] = { ...next[idx], [field]: val };
      return next;
    });
  };

  const handleRemoveRow = (idx) => {
    setItems(prev => {
      const next = prev.filter((_, i) => i !== idx);
      return next.length > 0 ? next : [{ ...cfg.emptyRow }];
    });
  };

  const handleNuevaFicha = () => {
    setFormData(prev => ({
      ...prev,
      referencia: '',
      ancho_cm: '',
      alto_cm: '',
      nombre_insumo: '',
      puntadas: '',
      ubicacion: '',
      observaciones: '',
      costo: ''
    }));
    setItems([{ ...cfg.emptyRow }]);
    setImages({ img_foto_lupa: null, img_medidas_ubicacion: null });
    setMessage(null);
    setStep(1);
  };

  const handleSubmit = async () => {
    if (!images.img_foto_lupa || !images.img_medidas_ubicacion) {
      setMessage({
        type: 'error',
        text: 'Sube ambas imágenes (Foto de Lupa y Medidas y Ubicación) en el paso 3 para continuar.'
      });
      return;
    }

    setSubmitting(true);
    setMessage(null);
    setStatusMsg(`Encolando generación de ficha de ${cfg.shortTitle}...`);

    try {
      const payload = {
        tipo,
        ...formData,
        ...images,
        items
      };
      const res = await axios.post(`${API_BASE}/generar-especial-async`, payload);

      if (res.data.task_id) {
        if (onQueueTask) {
          onQueueTask(res.data.task_id);
        }
        setMessage({
          type: 'success',
          text: `Ficha ${formData.referencia ? `${formData.referencia}_${tipo}.xlsm` : `de ${cfg.shortTitle}`} agregada a la cola. Se guardará y descargará automáticamente al finalizar.`
        });
        setStep(5);
      } else {
        throw new Error('No se recibió task_id de la API.');
      }
    } catch (err) {
      console.error(err);
      setMessage({
        type: 'error',
        text: err.response?.data?.detail || 'Error al iniciar generación en segundo plano.'
      });
    } finally {
      setSubmitting(false);
    }
  };

  const steps = [
    { id: 1, title: 'Diseño', icon: <Brush className="w-3.5 h-3.5" /> },
    { id: 2, title: 'Técnico', icon: <Layout className="w-3.5 h-3.5" /> },
    { id: 3, title: 'Visual', icon: <ImageIcon className="w-3.5 h-3.5" /> },
    { id: 4, title: cfg.step4Title, icon: <Layers className="w-3.5 h-3.5" /> }
  ];

  return (
    <div className="w-full slide-up">
      {/* Editorial Section Header */}
      <header className="mb-6 flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div className="flex items-center gap-3.5">
          <button
            type="button"
            onClick={onBack}
            className="btn-editorial-secondary"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            <span>Volver al Menú</span>
          </button>

          <div>
            <span className="eyebrow-editorial block" style={{ fontSize: '10px' }}>
              EQUIPO AG LAB
            </span>
            <h1 className="title-editorial-section text-2xl">
              {cfg.title}
            </h1>
          </div>
        </div>

        {/* Stepper Pills */}
        <div className="flex flex-wrap items-center gap-2">
          {steps.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => step < 5 && setStep(s.id)}
              className={`step-pill ${step === s.id ? 'pill-active' : 'pill-inactive'}`}
            >
              {s.icon}
              <span className="mono-tabular">{s.id}.</span>
              <span>{s.title}</span>
            </button>
          ))}
        </div>
      </header>

      {/* Editorial Card Container */}
      <div
        className="creative-card min-h-[540px] flex flex-col relative overflow-hidden"
        style={{ borderTop: `3px solid ${cfg.accentColor}` }}
      >
        {submitting && (
          <div className="absolute inset-0 bg-white/90 backdrop-blur-xs z-50 flex flex-col items-center justify-center p-12 text-center">
            <div className="w-14 h-14 border-2 border-[#e2e8f0] border-t-[#4f46e5] rounded-full animate-spin mb-4" />
            <span className="eyebrow-editorial mb-1">PROCESANDO FICHA</span>
            <h3 className="text-lg font-extrabold text-[#0f172a] tracking-[-0.3px]">{statusMsg}</h3>
          </div>
        )}

        {message && step !== 5 && (
          <div className="mb-6 p-4 rounded-xl bg-[#fef2f2] border border-[#fecaca] text-[#dc2626] flex items-center gap-3">
            <AlertCircle className="w-5 h-5 shrink-0" />
            <p className="font-bold text-xs uppercase tracking-wide m-0">{message.text}</p>
          </div>
        )}

        {/* PASO 1: DISEÑO / CABECERA */}
        {step === 1 && (
          <div className="space-y-6 flex-1">
            <div>
              <h2 className="title-editorial-section text-2xl">Esencia del Diseño</h2>
              <p className="text-[#64748b] text-xs font-medium mt-1 m-0">
                Define la cabecera editorial, ruta de proceso externo y pieza de esta ficha de {cfg.shortTitle.toLowerCase()}.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              {isLocal ? (
                <div className="md:col-span-2 bg-[#f8fafc] p-4 rounded-xl border border-[#e2e8f0]">
                  <label className="label-creative">Carpeta de Destino</label>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      name="output_folder"
                      className="input-creative flex-1"
                      value={formData.output_folder}
                      onChange={handleInputChange}
                      placeholder="Dejar vacío para usar carpeta /output"
                    />
                    <button
                      type="button"
                      onClick={async () => {
                        try {
                          const res = await axios.get(`${API_BASE}/select-folder`);
                          if (res.data.path) {
                            setFormData(prev => ({ ...prev, output_folder: res.data.path }));
                          }
                        } catch (err) {
                          console.error('Error seleccionando carpeta', err);
                        }
                      }}
                      className="btn-editorial-secondary px-3.5"
                      title="Seleccionar Carpeta"
                    >
                      <Layout className="w-4 h-4 text-[#4f46e5]" />
                      <span>Explorar</span>
                    </button>
                  </div>
                </div>
              ) : (
                <div className="md:col-span-2 p-3.5 bg-[#eef2ff] border border-[#c7d2fe] rounded-xl text-[#4338ca] text-xs font-bold flex items-center gap-2.5">
                  <Clock className="w-4 h-4 text-[#4f46e5] shrink-0" />
                  <span>Modo Web: Los archivos se descargarán de forma directa en tu computadora al finalizar.</span>
                </div>
              )}

              {[
                { label: 'Marca', name: 'marca', options: opciones.marca },
                { label: 'Línea', name: 'linea', options: opciones.linea },
                { label: 'Diseñador Gráfico', name: 'dis_grafico', options: opciones.dis_graf },
                { label: 'Diseñador Moda', name: 'dis_moda', options: opciones.dis_mod },
                { label: 'Campaña', name: 'campana', options: opciones.campana },
                { label: 'Año', name: 'anio', options: opciones.anio },
                { label: 'Proceso', name: 'proceso', options: procesosList },
                { label: 'Pieza', name: 'pieza', options: piezasList },
                { label: 'Ruta Proceso Externo', name: 'ruta_proceso_externo', options: rutasList },
              ].map((f) => (
                <div key={f.name}>
                  <label className="label-creative">{f.label}</label>
                  <select
                    name={f.name}
                    className="input-creative"
                    value={formData[f.name]}
                    onChange={handleInputChange}
                  >
                    <option value="">Seleccionar...</option>
                    {f.options?.map(o => <option key={o} value={o}>{o}</option>)}
                  </select>
                </div>
              ))}

              <div>
                <label className="label-creative">Fecha Ficha</label>
                <input
                  type="date"
                  name="fecha_ficha"
                  className="input-creative mono-tabular"
                  value={formData.fecha_ficha}
                  onChange={handleInputChange}
                />
              </div>
            </div>
          </div>
        )}

        {/* PASO 2: CONSTRUCCIÓN TÉCNICA */}
        {step === 2 && (
          <div className="space-y-6 flex-1">
            <div>
              <h2 className="title-editorial-section text-2xl">Construcción Técnica</h2>
              <p className="text-[#64748b] text-xs font-medium mt-1 m-0">
                Busca la tela por nombre o código para enlazar el VLOOKUP automáticamente, e ingresa dimensiones y datos técnicos.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              {/* Buscador Inteligente de Tela Base + Código */}
              <div className="md:col-span-2 relative">
                <label className="label-creative">
                  Tela Base (Buscar por Nombre o Código de Tela)
                </label>
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[#64748b]" />
                  <input
                    type="text"
                    className="input-creative pl-9 pr-9"
                    value={telaSearch}
                    onFocus={() => setShowTelaDropdown(true)}
                    onBlur={() => setTimeout(() => setShowTelaDropdown(false), 180)}
                    onChange={(e) => {
                      const val = e.target.value;
                      setTelaSearch(val);
                      setFormData(prev => ({ ...prev, tela_base: val }));
                      setShowTelaDropdown(true);
                    }}
                    placeholder="Ej: 6509963 o OSAKA NEGRO..."
                  />
                  {telaSearch && (
                    <button
                      type="button"
                      onClick={() => {
                        setTelaSearch('');
                        setFormData(prev => ({ ...prev, codigo_tela: '', tela_base: '', tipo_base: '' }));
                      }}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#94a3b8] hover:text-[#0f172a] bg-transparent border-0 cursor-pointer p-1"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  )}
                </div>

                {showTelaDropdown && filteredTelas.length > 0 && (
                  <div className="absolute left-0 right-0 mt-1.5 bg-[#ffffff] border border-[#cbd5e1] rounded-xl shadow-2xl z-40 max-h-60 overflow-y-auto p-1.5">
                    {filteredTelas.map((t, i) => (
                      <button
                        key={`${t.codigo}-${i}`}
                        type="button"
                        onMouseDown={() => handleSelectTela(t)}
                        className="w-full text-left px-3 py-2 hover:bg-[#eef2ff] rounded-lg flex items-center justify-between gap-2 cursor-pointer bg-transparent border-0"
                      >
                        <span className="text-xs font-bold text-[#0f172a] truncate">{t.nombre}</span>
                        <div className="flex items-center gap-1.5 shrink-0">
                          {t.codigo && (
                            <span className="badge-hashtag mono-tabular" style={{ fontSize: '10px', padding: '1px 7px' }}>
                              {t.codigo}
                            </span>
                          )}
                          {t.clasificacion && (
                            <span className="badge-hashtag badge-hashtag-neutral" style={{ fontSize: '10px', padding: '1px 7px' }}>
                              {t.clasificacion}
                            </span>
                          )}
                        </div>
                      </button>
                    ))}
                  </div>
                )}

                {(formData.codigo_tela || formData.tipo_base) && (
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    {formData.codigo_tela && (
                      <span className="badge-hashtag badge-hashtag-emerald mono-tabular">
                        <Check className="w-3 h-3" /> CÓDIGO TELA: {formData.codigo_tela}
                      </span>
                    )}
                    {formData.tipo_base && (
                      <span className="badge-hashtag badge-hashtag-neutral">
                        TIPO DE BASE: {formData.tipo_base}
                      </span>
                    )}
                  </div>
                )}
              </div>

              <div>
                <label className="label-creative">Código Tela (Celda J5)</label>
                <input
                  type="text"
                  name="codigo_tela"
                  className="input-creative mono-tabular"
                  value={formData.codigo_tela}
                  onChange={handleInputChange}
                  placeholder="Auto al elegir tela o escribir código..."
                />
              </div>

              <div>
                <label className="label-creative">Referencia</label>
                <input
                  type="text"
                  name="referencia"
                  className="input-creative mono-tabular"
                  value={formData.referencia}
                  onChange={handleInputChange}
                  placeholder={cfg.refPlaceholder}
                />
              </div>

              <div>
                <label className="label-creative">Ancho (CM)</label>
                <input
                  type="text"
                  name="ancho_cm"
                  className="input-creative mono-tabular"
                  value={formData.ancho_cm}
                  onChange={handleInputChange}
                  placeholder="Ej: 8.5"
                />
              </div>

              <div>
                <label className="label-creative">Altura (CM)</label>
                <input
                  type="text"
                  name="alto_cm"
                  className="input-creative mono-tabular"
                  value={formData.alto_cm}
                  onChange={handleInputChange}
                  placeholder="Ej: 6"
                />
              </div>

              {/* Campo Diferencial Fila 22 */}
              {isBordado ? (
                <div className="md:col-span-2">
                  <label className="label-creative">Número de Puntadas (Celda B22)</label>
                  <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                    <input
                      type="number"
                      name="puntadas"
                      className="input-creative mono-tabular sm:max-w-xs"
                      value={formData.puntadas}
                      onChange={handleInputChange}
                      placeholder="Ej: 4500"
                    />
                    {costoEstimadoBordado && (
                      <div className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-[#ecfdf5] border border-[#a7f3d0] text-[#065f46] text-xs font-bold mono-tabular">
                        <Sparkles className="w-3.5 h-3.5 text-[#059669]" />
                        <span>
                          Costo estimado Excel (J24): ${costoEstimadoBordado.valor.toLocaleString('es-CO')} ({costoEstimadoBordado.hilo} × {costoEstimadoBordado.tarifa})
                        </span>
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="md:col-span-2">
                  <label className="label-creative">Nombre / Código de Insumo (Celda C22)</label>
                  <input
                    type="text"
                    name="nombre_insumo"
                    className="input-creative mono-tabular"
                    value={formData.nombre_insumo}
                    onChange={handleInputChange}
                    placeholder="Ej: 6003470 o descripción del insumo..."
                  />
                  {insumosCatalogo.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                      <span className="text-[10px] font-bold text-[#64748b] uppercase tracking-wider mr-1">
                        Catálogo Hoja2:
                      </span>
                      {insumosCatalogo.map((ins, i) => (
                        <button
                          key={`${ins.codigo}-${i}`}
                          type="button"
                          onClick={() => handleSelectInsumo(ins)}
                          className={`text-[10.5px] font-bold px-2.5 py-1 rounded-lg border transition-colors cursor-pointer ${
                            formData.nombre_insumo === ins.codigo
                              ? 'bg-[#000000] text-white border-[#000000]'
                              : 'bg-[#f8fafc] text-[#334155] border-[#e2e8f0] hover:border-[#4f46e5]'
                          }`}
                          title={`Autocompletar código ${ins.codigo} (${ins.material} - ${ins.color})`}
                        >
                          <span className="mono-tabular">{ins.codigo}</span>
                          {ins.material ? ` · ${ins.material}` : ''}
                          {ins.color ? ` (${ins.color})` : ''}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}

        {/* PASO 3: VISUAL */}
        {step === 3 && (
          <div className="space-y-6 flex-1">
            <div>
              <h2 className="title-editorial-section text-2xl">Moodboard Visual</h2>
              <p className="text-[#64748b] text-xs font-medium mt-1 m-0">
                Adjunta o pega directamente con Ctrl+V la Foto de Lupa (arte / detalle) y el diagrama de Medidas y Ubicación.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              {[
                { label: 'Foto de Lupa (Zona Izquierda)', field: 'img_foto_lupa', ref: fileInputLupa, icon: <ImageIcon /> },
                { label: 'Medidas y Ubicación (Zona Derecha)', field: 'img_medidas_ubicacion', ref: fileInputMedidas, icon: <MousePointer2 /> }
              ].map((box) => (
                <div key={box.field} className="space-y-2">
                  <label className="label-creative">{box.label}</label>
                  <div
                    className={`upload-area h-64 outline-none ${
                      activeField === box.field ? 'border-[#4f46e5] bg-[#eef2ff]/60 ring-3 ring-[#eef2ff]' : ''
                    }`}
                    onPaste={(e) => handlePaste(e, box.field)}
                    onFocus={() => setActiveField(box.field)}
                    onBlur={() => setActiveField(null)}
                    onClick={() => box.ref.current.click()}
                    tabIndex="0"
                  >
                    {images[box.field] ? (
                      <img src={images[box.field]} alt={box.label} className="w-full h-full object-contain p-3" />
                    ) : (
                      <div className="flex flex-col items-center text-center">
                        <div className="w-11 h-11 bg-[#ffffff] border border-[#e2e8f0] shadow-xs rounded-xl flex items-center justify-center mb-3">
                          {React.cloneElement(box.icon, { className: 'w-5 h-5 text-[#4f46e5]' })}
                        </div>
                        <p className="text-[#0f172a] font-bold text-xs mb-1 m-0">
                          Haz clic para subir o pega aquí (Ctrl + V)
                        </p>
                      </div>
                    )}
                    <input
                      type="file"
                      ref={box.ref}
                      className="hidden"
                      accept="image/*"
                      onChange={(e) => handleFileChange(e, box.field)}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* PASO 4: INSUMOS (PIEDRAS/PERLA) O HILOS (BORDADO) */}
        {step === 4 && (
          <div className="space-y-6 flex-1">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <div className="flex items-center gap-2.5">
                  <h2 className="title-editorial-section text-2xl">{cfg.step4Heading}</h2>
                  <span className="badge-hashtag badge-hashtag-neutral mono-tabular">
                    {items.length} / {cfg.maxRows} FILAS
                  </span>
                </div>
                <p className="text-[#64748b] text-xs font-medium mt-1 m-0">
                  {cfg.step4Subheading}
                </p>
              </div>
              <button
                type="button"
                onClick={handleAddRow}
                disabled={items.length >= cfg.maxRows}
                className="btn-editorial-black disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Plus className="w-4 h-4" />
                <span>{cfg.addRowLabel}</span>
              </button>
            </div>

            <div className="space-y-3">
              {items.map((row, i) => (
                <div
                  key={i}
                  className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 p-3.5 bg-[#f8fafc] rounded-xl border border-[#e2e8f0]"
                >
                  <span className="mono-tabular text-[11px] font-extrabold text-[#64748b] px-1">
                    #{i + 1}
                  </span>

                  {isBordado ? (
                    <>
                      <select
                        className="input-creative flex-1"
                        value={row.hilo}
                        onChange={(e) => handleUpdateRow(i, 'hilo', e.target.value)}
                      >
                        <option value="">Tipo de Hilo...</option>
                        {hilosList.map(h => <option key={h} value={h}>{h}</option>)}
                      </select>
                      <input
                        type="text"
                        className="input-creative flex-1"
                        value={row.color}
                        onChange={(e) => handleUpdateRow(i, 'color', e.target.value)}
                        placeholder="Nombre del Color"
                      />
                      <input
                        type="text"
                        className="input-creative mono-tabular flex-1"
                        value={row.pantone}
                        onChange={(e) => handleUpdateRow(i, 'pantone', e.target.value)}
                        placeholder="Código Pantone"
                      />
                    </>
                  ) : (
                    <>
                      <input
                        type="text"
                        className="input-creative flex-[1.5]"
                        value={row.material}
                        onChange={(e) => handleUpdateRow(i, 'material', e.target.value)}
                        placeholder="Material (ej: PERLA ARANA GOLPE 6MM)"
                      />
                      <input
                        type="text"
                        className="input-creative flex-1"
                        value={row.color}
                        onChange={(e) => handleUpdateRow(i, 'color', e.target.value)}
                        placeholder="Color (ej: BLANCO)"
                      />
                      <input
                        type="text"
                        className="input-creative mono-tabular sm:w-28"
                        value={row.und}
                        onChange={(e) => handleUpdateRow(i, 'und', e.target.value)}
                        placeholder="UND"
                      />
                    </>
                  )}

                  <button
                    type="button"
                    onClick={() => handleRemoveRow(i)}
                    className="p-2 text-[#64748b] hover:text-[#dc2626] hover:bg-[#fef2f2] rounded-lg transition-colors cursor-pointer bg-transparent border-0"
                    title="Eliminar fila"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>

            {/* Bloques combinados inferiores (Ubicación / Observaciones / Costo) */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5 pt-2 border-t border-[#f1f5f9]">
              <div className={isBordado ? 'md:col-span-2' : ''}>
                <label className="label-creative">
                  Ubicación {isBordado ? '(Bloque D24:I27)' : '(Bloque D24:E27)'}
                </label>
                <textarea
                  name="ubicacion"
                  className="input-creative h-20 resize-none"
                  value={formData.ubicacion}
                  onChange={handleInputChange}
                  placeholder={cfg.ubicacionPlaceholder}
                />
              </div>

              {!isBordado && (
                <>
                  <div>
                    <label className="label-creative">Observaciones (Bloque F25:I27)</label>
                    <textarea
                      name="observaciones"
                      className="input-creative h-20 resize-none"
                      value={formData.observaciones}
                      onChange={handleInputChange}
                      placeholder={cfg.observacionesPlaceholder}
                    />
                  </div>
                  <div>
                    <label className="label-creative">Costo (Opcional — Celda J25:K27)</label>
                    <input
                      type="text"
                      name="costo"
                      className="input-creative mono-tabular"
                      value={formData.costo}
                      onChange={handleInputChange}
                      placeholder="Dejar vacío si lo diligencia ingeniería..."
                    />
                  </div>
                </>
              )}

              {isBordado && (
                <div className="md:col-span-2 p-3.5 rounded-xl bg-[#f8fafc] border border-[#e2e8f0] flex items-center justify-between flex-wrap gap-2">
                  <div>
                    <span className="label-creative mb-0.5">Costo Automático en Excel (Celda J24)</span>
                    <p className="text-[11px] text-[#64748b] m-0">
                      Se conserva intacta la fórmula <code>=IF(A24=&quot;LUREX&quot;, B22*0.55, B22*0.45)</code>.
                    </p>
                  </div>
                  {costoEstimadoBordado ? (
                    <span className="badge-hashtag badge-hashtag-emerald mono-tabular text-xs">
                      Est. ${costoEstimadoBordado.valor.toLocaleString('es-CO')}
                    </span>
                  ) : (
                    <span className="badge-hashtag badge-hashtag-neutral">
                      Ingresa puntadas en paso 2
                    </span>
                  )}
                </div>
              )}
            </div>
          </div>
        )}

        {/* PASO 5: CONFIRMACIÓN */}
        {step === 5 && (
          <div className="flex flex-col items-center justify-center py-16 text-center flex-1">
            <div className="w-16 h-16 bg-[#ecfdf5] text-[#059669] border border-[#a7f3d0] rounded-full flex items-center justify-center mb-5">
              <CheckCircle className="w-8 h-8" />
            </div>
            <span className="eyebrow-editorial mb-1.5">EQUIPO AG LAB</span>
            <h2 className="title-editorial-hero text-3xl mb-2">¡Ficha en Cola!</h2>
            <p className="text-[#475569] max-w-md mb-8 text-sm">{message?.text}</p>
            <button onClick={handleNuevaFicha} className="btn-creative btn-next px-8">
              + Nueva Ficha de {cfg.shortTitle}
            </button>
          </div>
        )}

        {/* Navegación Inferior */}
        {step < 5 && (
          <div className="mt-8 pt-5 border-t border-[#f1f5f9] flex gap-3">
            <button
              type="button"
              onClick={() => setStep(s => s - 1)}
              disabled={step === 1}
              className="btn-creative btn-back flex-1 disabled:opacity-0 disabled:pointer-events-none"
            >
              <ChevronLeft className="w-4 h-4" /> Atrás
            </button>
            {step < 4 ? (
              <button
                type="button"
                onClick={() => setStep(s => s + 1)}
                className="btn-creative btn-next flex-1"
              >
                Continuar <ChevronRight className="w-4 h-4" />
              </button>
            ) : (
              <button
                type="button"
                onClick={handleSubmit}
                disabled={submitting}
                className="btn-creative flex-[2] bg-[#000000] text-white hover:bg-[#1e293b]"
              >
                {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
                <span>Finalizar y Generar Ficha</span>
              </button>
            )}
          </div>
        )}
      </div>

      {/* Official Logos Showcase */}
      <footer className="mt-8 flex justify-center">
        <div className="inline-flex items-center justify-center gap-6 px-7 py-3.5 rounded-2xl bg-[#ffffff] border border-[#e2e8f0] shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
          <img src="/ag-b.png" alt="AG LAB" className="official-logo official-logo-ag" />
          <span className="brand-logos-divider" style={{ height: '24px' }} />
          <img src="/AZZORTI.png" alt="AZZORTI" className="official-logo official-logo-azzorti" />
          <span className="brand-logos-divider" style={{ height: '24px' }} />
          <img src="/LIVVA.png" alt="LIVVA" className="official-logo official-logo-livva" />
        </div>
      </footer>
    </div>
  );
}
