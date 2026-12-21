#pragma once
// Generic strict JSON framing and generated-descriptor codec. No domain names.
#include <charconv>
#include <cctype>
#include <cstdint>
#include <map>
#include <iostream>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <variant>
#include <vector>
#include "generated/contracts.hpp"
namespace wire {
struct Json {
  using Object = std::map<std::string, Json>;
  using Array = std::vector<Json>;
  std::variant<std::nullptr_t, bool, std::int64_t, std::string, Array, Object> value;
  Json(): value(nullptr) {}
  Json(bool x): value(x) {}
  Json(std::int64_t x): value(x) {}
  Json(const std::string& x): value(x) {}
  Json(const char* x): value(std::string(x)) {}
  Json(Array x): value(std::move(x)) {}
  Json(Object x): value(std::move(x)) {}
  const Object& object() const { return std::get<Object>(value); }
  const Json& at(const std::string& name) const { return object().at(name); }
  const std::string& string() const { return std::get<std::string>(value); }
};
[[noreturn]] inline void fail(const std::string& s) { throw std::runtime_error(s); }
class Parser {
  const std::string& text;
  std::size_t p=0;
  void ws() { while(p<text.size() && (text[p]==' '||text[p]=='\n'||text[p]=='\r'||text[p]=='\t')) ++p; }
  char take() { if(p>=text.size()) fail("unexpected JSON EOF"); return text[p++]; }
  bool match(char c) { ws(); if(p<text.size()&&text[p]==c){++p;return true;}return false; }
  unsigned hex4() {
    unsigned v=0;
    for(int i=0;i<4;i++){ char c=take(); unsigned d;
      if(c>='0'&&c<='9')d=c-'0';else if(c>='a'&&c<='f')d=c-'a'+10;
      else if(c>='A'&&c<='F')d=c-'A'+10;else fail("bad unicode escape");
      v=v*16+d;
    } return v;
  }
  static void utf8(std::string& out,unsigned c){
    if(c<0x80)out+=static_cast<char>(c);
    else if(c<0x800){out+=static_cast<char>(0xc0|(c>>6));out+=static_cast<char>(0x80|(c&63));}
    else if(c<0x10000){out+=static_cast<char>(0xe0|(c>>12));out+=static_cast<char>(0x80|((c>>6)&63));out+=static_cast<char>(0x80|(c&63));}
    else{out+=static_cast<char>(0xf0|(c>>18));out+=static_cast<char>(0x80|((c>>12)&63));out+=static_cast<char>(0x80|((c>>6)&63));out+=static_cast<char>(0x80|(c&63));}
  }
  std::string str(){
    if(take()!='"')fail("expected JSON string");
    std::string out;
    while(true){ unsigned char c=static_cast<unsigned char>(take());if(c=='"')return out;
      if(c<32)fail("JSON control character");
      if(c!='\\'){out+=static_cast<char>(c);continue;}
      switch(take()){
        case '"':out+='"';break;case '\\':out+='\\';break;case '/':out+='/';break;
        case 'b':out+='\b';break;case 'f':out+='\f';break;case 'n':out+='\n';break;case 'r':out+='\r';break;case 't':out+='\t';break;
        case 'u':{unsigned n=hex4();if(n>=0xd800&&n<=0xdbff){if(take()!='\\'||take()!='u')fail("missing low surrogate");unsigned low=hex4();if(low<0xdc00||low>0xdfff)fail("bad low surrogate");n=0x10000+((n-0xd800)<<10)+(low-0xdc00);}else if(n>=0xdc00&&n<=0xdfff)fail("unpaired low surrogate");utf8(out,n);break;}
        default:fail("bad JSON escape");
      }
    }
  }
  Json parse(unsigned depth){
    if(depth>64)fail("JSON depth bound");
    ws();if(p>=text.size())fail("empty JSON");char c=text[p];
    if(c=='"')return Json(str());
    if(c=='{'){++p;Json::Object o;if(match('}'))return Json(o);do{ws();std::string key=str();if(!match(':'))fail("expected colon");if(!o.emplace(key,parse(depth+1)).second)fail("duplicate JSON key");}while(match(','));if(!match('}'))fail("expected object end");return Json(o);}
    if(c=='['){++p;Json::Array a;if(match(']'))return Json(a);do{a.push_back(parse(depth+1));}while(match(','));if(!match(']'))fail("expected array end");return Json(a);}
    if(c=='t'&&text.compare(p,4,"true")==0){p+=4;return Json(true);}if(c=='f'&&text.compare(p,5,"false")==0){p+=5;return Json(false);}if(c=='n'&&text.compare(p,4,"null")==0){p+=4;return Json();}
    std::size_t start=p;if(c=='-')++p;if(p>=text.size()||!std::isdigit(static_cast<unsigned char>(text[p])))fail("expected integer");
    if(text[p]=='0')++p;else while(p<text.size()&&std::isdigit(static_cast<unsigned char>(text[p])))++p;
    std::int64_t n=0;auto [end,ec]=std::from_chars(text.data()+start,text.data()+p,n);if(ec!=std::errc()||end!=text.data()+p||n>9007199254740991LL||n< -9007199254740991LL)fail("unsafe JSON integer");return Json(n);
  }
public:
  explicit Parser(const std::string& t):text(t){}
  Json run(){if(text.size()>1048576)fail("JSON frame too large");Json x=parse(0);ws();if(p!=text.size())fail("trailing JSON");return x;}
};
inline Json parse(const std::string& text){return Parser(text).run();}
inline std::string quote(const std::string& text){std::string out="\"";const char* hex="0123456789abcdef";for(unsigned char c:text){if(c=='"'||c=='\\'){out+='\\';out+=static_cast<char>(c);}else if(c<32){out+="\\u00";out+=hex[c>>4];out+=hex[c&15];}else out+=static_cast<char>(c);}return out+'"';}
inline std::string dump(const Json& j){return std::visit([](const auto& x)->std::string{using T=std::decay_t<decltype(x)>;if constexpr(std::is_same_v<T,std::nullptr_t>)return "null";else if constexpr(std::is_same_v<T,bool>)return x?"true":"false";else if constexpr(std::is_same_v<T,std::int64_t>)return std::to_string(x);else if constexpr(std::is_same_v<T,std::string>)return quote(x);else{std::string out;bool first=true;if constexpr(std::is_same_v<T,Json::Object>){out="{";for(const auto& [k,v]:x){if(!first)out+=',';first=false;out+=quote(k)+":"+dump(v);}return out+'}';}else{out="[";for(const auto& v:x){if(!first)out+=',';first=false;out+=dump(v);}return out+']';}}},j.value);}
namespace gen=semantiscope::generated;
template<class T>concept Record=requires{gen::Descriptor<T>::name;};
template<class T>struct Vector:std::false_type{};
template<class T,class A>struct Vector<std::vector<T,A>>:std::true_type{};
template<class T> Json encode(const T& x){
  if constexpr(Record<T>){Json::Object o;gen::reflect(x,[&](const char* name,const auto& member){o.emplace(name,encode(member));});return Json(o);}
  else if constexpr(Vector<T>::value){Json::Array a;for(const auto& member:x)a.push_back(encode(member));return Json(a);}
  else if constexpr(std::is_same_v<T,std::string>||std::is_same_v<T,bool>||std::is_same_v<T,std::int64_t>)return Json(x);
  else static_assert(sizeof(T)==0,"unsupported generated type");
}
template<class T>T decode(const Json& x){T out{};
  if constexpr(Record<T>){std::size_t count=0;gen::reflect(out,[&](const char* name,auto& member){using M=std::decay_t<decltype(member)>;member=decode<M>(x.at(name));++count;});if(count!=x.object().size())fail("unknown record fields");}
  else if constexpr(Vector<T>::value){for(const auto& member:std::get<Json::Array>(x.value))out.push_back(decode<typename T::value_type>(member));}
  else if constexpr(std::is_same_v<T,std::string>||std::is_same_v<T,bool>||std::is_same_v<T,std::int64_t>)out=std::get<T>(x.value);
  else static_assert(sizeof(T)==0,"unsupported generated type");
  return out;
}
inline Json envelope(const char* tag,Json value){return Json(Json::Object{{"tag",Json(tag)},{"value",std::move(value)}});}
inline Json receive(){std::string line;if(!std::getline(std::cin,line))fail("protocol EOF");return parse(line);}
inline void send(const Json& value){std::cout<<dump(value)<<'\n'<<std::flush;}
inline const Json& payload(const Json& j,const char* tag){if(j.object().size()!=2||j.at("tag").string()!=tag)fail(std::string("expected ")+tag);return j.at("value");}
}
